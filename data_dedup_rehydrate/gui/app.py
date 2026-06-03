import queue
import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from ..core.chunkstore import build_chunk_store
from ..core.ntfs_raw import RawNtfs
from ..core.rehydrator import restore_entry
from ..core.scanner import scan_raw


class DataDedupApp(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("Data Dedup Rehydrate")
        self.geometry("1100x700")
        self.raw_var = tk.StringVar()
        self.mft_var = tk.StringVar()
        self.dedup_var = tk.StringVar()
        self.out_var = tk.StringVar(value=str(Path.cwd()))
        self.search_var = tk.StringVar()
        self.status_var = tk.StringVar(value="Ready")
        self.entries = []
        self.visible = []
        self.selected = set()
        self.q = queue.Queue()
        self._build()
        self.search_var.trace_add("write", lambda *_: self.refresh_table())
        self.after(100, self.drain_queue)

    def _build(self):
        root = ttk.Frame(self, padding=8)
        root.pack(fill="both", expand=True)

        inputs = ttk.LabelFrame(root, text="Inputs", padding=8)
        inputs.pack(fill="x")
        self._row(inputs, 0, "Raw image", self.raw_var, self.browse_raw)
        self._row(inputs, 1, "Extracted $MFT", self.mft_var, self.browse_mft)
        self._row(inputs, 2, "Dedup folder", self.dedup_var, self.browse_dedup)
        self._row(inputs, 3, "Output dir", self.out_var, self.browse_out)

        actions = ttk.Frame(root)
        actions.pack(fill="x", pady=(8, 4))
        ttk.Button(actions, text="Scan", command=self.start_scan).pack(side="left")
        ttk.Button(actions, text="Select visible", command=self.select_visible).pack(side="left", padx=(6, 0))
        ttk.Button(actions, text="Clear", command=self.clear_selection).pack(side="left", padx=(6, 0))
        ttk.Button(actions, text="Restore selected", command=self.start_restore).pack(side="left", padx=(6, 0))
        ttk.Label(actions, text="Search").pack(side="left", padx=(24, 6))
        ttk.Entry(actions, textvariable=self.search_var, width=45).pack(side="left", fill="x", expand=True)

        table_frame = ttk.Frame(root)
        table_frame.pack(fill="both", expand=True, pady=(4, 4))
        columns = ("sel", "path", "size", "key", "status")
        self.tree = ttk.Treeview(table_frame, columns=columns, show="headings", selectmode="browse")
        self.tree.heading("sel", text="Sel")
        self.tree.heading("path", text="Path")
        self.tree.heading("size", text="Size")
        self.tree.heading("key", text="Stream key")
        self.tree.heading("status", text="Status")
        self.tree.column("sel", width=45, anchor="center", stretch=False)
        self.tree.column("path", width=470)
        self.tree.column("size", width=100, anchor="e", stretch=False)
        self.tree.column("key", width=260, stretch=False)
        self.tree.column("status", width=120, stretch=False)
        yscroll = ttk.Scrollbar(table_frame, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=yscroll.set)
        self.tree.pack(side="left", fill="both", expand=True)
        yscroll.pack(side="right", fill="y")
        self.tree.bind("<Double-1>", self.toggle_current)
        self.tree.bind("<space>", self.toggle_current)

        log_frame = ttk.LabelFrame(root, text="Log", padding=4)
        log_frame.pack(fill="both", expand=False)
        self.log = tk.Text(log_frame, height=7, wrap="word")
        self.log.pack(fill="both", expand=True)

        status = ttk.Frame(root)
        status.pack(fill="x", pady=(4, 0))
        ttk.Label(status, textvariable=self.status_var).pack(side="left")

    def _row(self, parent, row, label, var, browse):
        ttk.Label(parent, text=label).grid(row=row, column=0, sticky="w", padx=(0, 8), pady=2)
        ttk.Entry(parent, textvariable=var).grid(row=row, column=1, sticky="ew", pady=2)
        ttk.Button(parent, text="Browse", command=browse).grid(row=row, column=2, padx=(8, 0), pady=2)
        parent.columnconfigure(1, weight=1)

    def browse_raw(self):
        path = filedialog.askopenfilename(title="Select raw image")
        if path:
            self.raw_var.set(path)

    def browse_mft(self):
        path = filedialog.askopenfilename(title="Select extracted $MFT")
        if path:
            self.mft_var.set(path)

    def browse_dedup(self):
        path = filedialog.askdirectory(title="Select Dedup or ChunkStore folder")
        if path:
            self.dedup_var.set(path)

    def browse_out(self):
        path = filedialog.askdirectory(title="Select output directory")
        if path:
            self.out_var.set(path)

    def append_log(self, text):
        self.log.insert("end", text + "\n")
        self.log.see("end")

    def start_scan(self):
        raw = self.raw_var.get().strip()
        if not raw:
            messagebox.showerror("Missing input", "Raw image is required.")
            return
        dedup = self.dedup_var.get().strip() or None
        self.status_var.set("Scanning...")
        self.entries = []
        self.selected.clear()
        self.refresh_table()
        threading.Thread(target=self.scan_worker, args=(raw, dedup), daemon=True).start()

    def scan_worker(self, raw, dedup):
        try:
            entries = scan_raw(raw, dedup, verify=True)
            self.q.put(("scan_done", entries))
        except Exception as exc:
            self.q.put(("error", str(exc)))

    def start_restore(self):
        chosen = [e for e in self.entries if e.recno in self.selected]
        if not chosen:
            messagebox.showerror("No selection", "Select at least one file.")
            return
        raw = self.raw_var.get().strip()
        out_dir = self.out_var.get().strip() or str(Path.cwd())
        dedup = self.dedup_var.get().strip() or None
        self.status_var.set("Restoring...")
        threading.Thread(target=self.restore_worker, args=(raw, dedup, out_dir, chosen), daemon=True).start()

    def restore_worker(self, raw, dedup, out_dir, chosen):
        ntfs = RawNtfs(raw)
        try:
            store = build_chunk_store(ntfs, dedup)
            count = 0
            for entry in chosen:
                try:
                    out = restore_entry(entry, store, out_dir)
                    count += 1
                    self.q.put(("log", f"restored {entry.path} -> {out}"))
                except Exception as exc:
                    self.q.put(("log", f"failed {entry.path}: {exc}"))
            self.q.put(("restore_done", count))
        except Exception as exc:
            self.q.put(("error", str(exc)))
        finally:
            ntfs.close()

    def drain_queue(self):
        try:
            while True:
                kind, payload = self.q.get_nowait()
                if kind == "scan_done":
                    self.entries = payload
                    self.refresh_table()
                    self.status_var.set(f"Scan complete: {len(payload)} files")
                    self.append_log(f"scan complete: {len(payload)} files")
                elif kind == "restore_done":
                    self.status_var.set(f"Restore complete: {payload} files")
                    self.append_log(f"restore complete: {payload} files")
                elif kind == "log":
                    self.append_log(payload)
                elif kind == "error":
                    self.status_var.set("Error")
                    self.append_log(payload)
                    messagebox.showerror("Error", payload)
        except queue.Empty:
            pass
        self.after(100, self.drain_queue)

    def refresh_table(self):
        term = self.search_var.get().lower().strip()
        self.tree.delete(*self.tree.get_children())
        self.visible = [e for e in self.entries if not term or term in e.path.lower() or term in e.name.lower()]
        for entry in self.visible:
            mark = "x" if entry.recno in self.selected else ""
            self.tree.insert("", "end", iid=str(entry.recno), values=(mark, entry.path, entry.size, entry.stream_key_hex, entry.status))
        self.status_var.set(f"{len(self.visible)} shown / {len(self.entries)} total")

    def toggle_current(self, event=None):
        item = self.tree.focus()
        if not item:
            return "break"
        recno = int(item)
        if recno in self.selected:
            self.selected.remove(recno)
        else:
            self.selected.add(recno)
        self.refresh_table()
        return "break"

    def select_visible(self):
        for entry in self.visible:
            self.selected.add(entry.recno)
        self.refresh_table()

    def clear_selection(self):
        self.selected.clear()
        self.refresh_table()


def main():
    app = DataDedupApp()
    app.mainloop()
