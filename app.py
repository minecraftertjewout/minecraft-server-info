import base64
import json
import socket
import threading
import time
import urllib.error
import urllib.request
import csv
from pathlib import Path
import tkinter as tk
from tkinter import filedialog, messagebox
from tkinter.scrolledtext import ScrolledText

API_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)",
    "Accept": "application/json",
}

HISTORY_PATH = Path("servers_history.json")
AVATAR_DIR = Path("avatars")
AVATAR_CACHE_DIR = AVATAR_DIR / "cache"
DISPLAY_HEAD_SIZE = 64

try:
    from win10toast import ToastNotifier

    toaster = ToastNotifier()
except Exception:
    toaster = None


def notify(title: str, message: str) -> None:
    if toaster:
        try:
            toaster.show_toast(title, message, duration=5, threaded=True)
            return
        except Exception:
            pass
    try:
        messagebox.showinfo(title, message)
    except Exception:
        print(title, message)


def fetch_json(url: str, timeout: int = 10) -> dict:
    request = urllib.request.Request(url, headers=API_HEADERS)
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        return {"error": f"HTTP {exc.code}"}
    except urllib.error.URLError as exc:
        return {"error": str(exc.reason)}
    except json.JSONDecodeError:
        return {"error": "Ongeldige JSON-antwoord ontvangen."}


def measure_ping(host: str, port: int = 25565, timeout: float = 1.0) -> float | None:
    start = time.time()
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return (time.time() - start) * 1000.0
    except Exception:
        return None


def make_photo_image(image_bytes: bytes) -> tk.PhotoImage | None:
    try:
        encoded = base64.b64encode(image_bytes).decode("ascii")
        return tk.PhotoImage(data=encoded)
    except tk.TclError:
        return None


def update_chart(canvas: tk.Canvas, samples: list[int], pings: list[float]) -> None:
    canvas.delete("all")
    if not samples:
        return

    w = max(canvas.winfo_width(), 300)
    h = max(canvas.winfo_height(), 120)
    margin = 24
    canvas.create_rectangle(0, 0, w, h, fill=canvas["bg"], outline="")

    points = len(samples)
    step_x = max((w - margin * 2) / max(points - 1, 1), 1)
    max_players = max(max(samples), 1)
    max_ping = max((p for p in pings if p and p > 0), default=1)

    for i in range(5):
        y = margin + i * (h - margin * 2) / 4
        canvas.create_line(margin, y, w - margin, y, fill="#e8e8e8")

    player_coords = []
    for index, value in enumerate(samples):
        x = margin + index * step_x
        y = h - margin - (value / max_players) * (h - margin * 2)
        player_coords.append((x, y))

    for (x1, y1), (x2, y2) in zip(player_coords, player_coords[1:]):
        canvas.create_line(x1, y1, x2, y2, fill="#2b8cbe", width=2)

    ping_coords = []
    for index, value in enumerate(pings):
        if value and value > 0:
            x = margin + index * step_x
            y = h - margin - (value / max_ping) * (h - margin * 2)
            ping_coords.append((x, y))
        else:
            ping_coords.append(None)

    prev = None
    for point in ping_coords:
        if point is None:
            prev = None
            continue
        if prev is not None:
            canvas.create_line(prev[0], prev[1], point[0], point[1], fill="#de2d26", width=2)
        prev = point

    legend_x = w - margin - 150
    canvas.create_rectangle(legend_x, margin, legend_x + 140, margin + 46, fill="#ffffff", outline="#cccccc")
    canvas.create_line(legend_x + 10, margin + 14, legend_x + 35, margin + 14, fill="#2b8cbe", width=2)
    canvas.create_text(legend_x + 40, margin + 14, anchor="w", text="Players", font=(None, 9))
    canvas.create_line(legend_x + 10, margin + 32, legend_x + 35, margin + 32, fill="#de2d26", width=2)
    canvas.create_text(legend_x + 40, margin + 32, anchor="w", text="Ping (ms)", font=(None, 9))


def save_history(data: dict) -> None:
    try:
        HISTORY_PATH.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    except Exception:
        pass


def load_history() -> dict:
    if HISTORY_PATH.exists():
        try:
            return json.loads(HISTORY_PATH.read_text(encoding="utf-8"))
        except Exception:
            pass
    return {"history": [], "favorites": []}


def export_players_csv(result: dict, path: Path) -> bool:
    try:
        players = result.get("players", {}).get("list") or []
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("w", newline="", encoding="utf-8") as csv_file:
            writer = csv.writer(csv_file)
            writer.writerow(["name", "uuid"])
            for player in players:
                if isinstance(player, dict):
                    writer.writerow([player.get("name"), player.get("uuid")])
        return True
    except Exception:
        return False


def sanitize_filename(value: str) -> str:
    return "".join(ch if ch.isalnum() or ch in "-_" else "_" for ch in value).strip("_")


def get_avatar_cache_path(name: str, size: int) -> Path:
    safe_name = sanitize_filename(name)
    return AVATAR_CACHE_DIR / f"{safe_name}_{size}.png"


def fetch_avatar_bytes(name: str, size: int) -> bytes | None:
    cache_path = get_avatar_cache_path(name, size)
    if cache_path.exists():
        try:
            return cache_path.read_bytes()
        except Exception:
            pass

    AVATAR_CACHE_DIR.mkdir(parents=True, exist_ok=True)
    safe_name = sanitize_filename(name)
    url = f"https://mc-heads.net/avatar/{safe_name}/{size}"
    try:
        with urllib.request.urlopen(url, timeout=10) as response:
            data = response.read()
        try:
            cache_path.write_bytes(data)
        except Exception:
            pass
        return data
    except Exception:
        return None


def get_avatar_image(name: str, size: int = DISPLAY_HEAD_SIZE) -> tk.PhotoImage | None:
    image_bytes = fetch_avatar_bytes(name, size)
    if not image_bytes:
        return None
    return make_photo_image(image_bytes)


def download_avatar_files(heads: list[tuple[str, str]], dest: Path, size: int = DISPLAY_HEAD_SIZE) -> int:
    dest.mkdir(parents=True, exist_ok=True)
    saved = 0
    for name, _ in heads:
        data = fetch_avatar_bytes(name, size)
        if not data:
            continue
        try:
            safe_name = sanitize_filename(name)
            file_path = dest / f"{safe_name}_{size}.png"
            file_path.write_bytes(data)
            saved += 1
        except Exception:
            continue
    return saved


def show_raw_json(result: dict | None) -> None:
    if not result:
        messagebox.showinfo("Raw JSON", "Geen data beschikbaar")
        return

    window = tk.Toplevel()
    window.title("Raw JSON")
    window.geometry("700x520")

    text = ScrolledText(window, wrap="word")
    text.pack(fill="both", expand=True, padx=8, pady=8)
    text.insert("1.0", json.dumps(result, ensure_ascii=False, indent=2))
    text.config(state="disabled")

    def copy_json() -> None:
        window.clipboard_clear()
        window.clipboard_append(json.dumps(result, ensure_ascii=False))
        notify("JSON gekopieerd", "De JSON is naar het klembord gekopieerd.")

    tk.Button(window, text="Kopieer JSON", command=copy_json).pack(pady=(0, 8))


class MinecraftStatusApp:
    def __init__(self, root: tk.Tk):
        self.root = root
        self.root.title("Minecraft Server Status")
        self.root.geometry("920x720")
        self.root.minsize(780, 620)

        self.history_data = load_history()
        self.last_result: dict | None = None
        self.last_heads: list[tuple[str, str]] = []
        self.head_images: list[tk.PhotoImage] = []
        self.samples_players: list[int] = []
        self.samples_ping: list[float] = []
        self.auto_job: str | None = None
        self.auto_running = False
        self.last_status: str | None = None

        self.create_widgets()
        self.root.bind("<Return>", lambda event: self.query_server())

    def create_widgets(self) -> None:
        frame = tk.Frame(self.root, padx=10, pady=10)
        frame.pack(fill="both", expand=True)
        frame.grid_columnconfigure(0, weight=1)
        frame.grid_columnconfigure(1, weight=1)
        frame.grid_columnconfigure(2, weight=0)
        frame.grid_rowconfigure(3, weight=1)
        frame.grid_rowconfigure(5, weight=1)

        tk.Label(frame, text="Serveradres:").grid(row=0, column=0, sticky="w")
        self.address_var = tk.StringVar()
        self.address_entry = tk.Entry(frame, textvariable=self.address_var)
        self.address_entry.grid(row=0, column=1, sticky="we", padx=(8, 0))

        self.ping_label = tk.Label(frame, text="Ping: -")
        self.ping_label.grid(row=0, column=2, sticky="e")

        tk.Label(frame, text="Interval (s):").grid(row=1, column=0, sticky="w", pady=(8, 0))
        self.interval_spin = tk.Spinbox(frame, from_=1, to=3600, width=6)
        self.interval_spin.delete(0, "end")
        self.interval_spin.insert(0, "10")
        self.interval_spin.grid(row=1, column=1, sticky="w", pady=(8, 0))

        self.auto_button = tk.Button(frame, text="Start", width=12, command=self.toggle_auto_refresh)
        self.auto_button.grid(row=1, column=2, sticky="e", pady=(8, 0))

        tk.Button(frame, text="Ophalen", width=12, command=self.query_server).grid(row=0, column=3, padx=(10, 0))

        actions = tk.Frame(frame)
        actions.grid(row=1, column=3, rowspan=2, padx=(10, 0), sticky="nsew")
        actions.columnconfigure(0, weight=1)
        size_frame = tk.Frame(actions)
        size_frame.pack(fill="x", pady=(0, 6))
        tk.Label(size_frame, text="Head size:").pack(side="left")
        self.head_size_var = tk.IntVar(value=DISPLAY_HEAD_SIZE)
        self.head_size_spin = tk.Spinbox(size_frame, from_=32, to=256, width=6, textvariable=self.head_size_var)
        self.head_size_spin.pack(side="left", padx=(6, 0))

        tk.Button(actions, text="Raw JSON", width=16, command=self.open_raw_json).pack(fill="x", pady=2)
        tk.Button(actions, text="Toggle Fav", width=16, command=self.toggle_favorite).pack(fill="x", pady=2)
        tk.Button(actions, text="Export CSV", width=16, command=self.export_csv).pack(fill="x", pady=2)
        tk.Button(actions, text="Download Avatars", width=16, command=self.download_avatars).pack(fill="x", pady=2)
        tk.Button(actions, text="History", width=16, command=self.open_history_window).pack(fill="x", pady=2)

        self.output_text = ScrolledText(frame, wrap="word", state="disabled")
        self.output_text.grid(row=2, column=0, columnspan=4, pady=(12, 0), sticky="nsew")

        self.chart_canvas = tk.Canvas(frame, height=160, bg="#ffffff")
        self.chart_canvas.grid(row=3, column=0, columnspan=4, sticky="nsew", pady=(12, 0))
        self.chart_canvas.bind("<Configure>", lambda event: update_chart(self.chart_canvas, self.samples_players, self.samples_ping))

        heads_border = tk.Frame(frame, bd=1, relief="sunken")
        heads_border.grid(row=5, column=0, columnspan=4, sticky="nsew", pady=(12, 0))
        heads_border.grid_columnconfigure(0, weight=1)
        heads_border.grid_rowconfigure(0, weight=1)

        self.heads_canvas = tk.Canvas(heads_border, bg="#f6f6f6")
        self.heads_canvas.grid(row=0, column=0, sticky="nsew")

        scrollbar = tk.Scrollbar(heads_border, orient="vertical", command=self.heads_canvas.yview)
        scrollbar.grid(row=0, column=1, sticky="ns")
        self.heads_canvas.configure(yscrollcommand=scrollbar.set)

        self.heads_container = tk.Frame(self.heads_canvas, bg="#f6f6f6")
        self.heads_window = self.heads_canvas.create_window((0, 0), window=self.heads_container, anchor="nw")
        self.heads_container.bind("<Configure>", self.update_head_scroll)
        self.heads_canvas.bind("<Configure>", self.on_heads_canvas_configure)

        self.status_bar = tk.Label(frame, text="Klaar", anchor="w")
        self.status_bar.grid(row=6, column=0, columnspan=4, sticky="we", pady=(8, 0))

    def update_head_scroll(self, event: tk.Event) -> None:
        self.heads_canvas.configure(scrollregion=self.heads_canvas.bbox("all"))

    def on_heads_canvas_configure(self, event: tk.Event) -> None:
        try:
            # ensure the inner container matches the canvas width so columns can expand
            self.heads_canvas.itemconfigure(self.heads_window, width=self.heads_canvas.winfo_width())
        except Exception:
            pass

    def set_status(self, text: str) -> None:
        self.status_bar.config(text=text)

    def query_server(self, interval_ms: int = 0) -> None:
        address = self.address_var.get().strip()
        if not address:
            messagebox.showwarning("Waarschuwing", "Voer eerst een serveradres in.")
            return

        self.set_status("Ophalen serverinformatie...")
        thread = threading.Thread(target=self.fetch_and_render, args=(address, interval_ms), daemon=True)
        thread.start()

    def fetch_and_render(self, address: str, interval_ms: int) -> None:
        url = f"https://api.mcsrvstat.us/3/{address}"
        result = fetch_json(url)
        heads = self.extract_player_heads(result)
        ping_ms = self.ping_server(result)
        self.root.after(0, lambda: self.update_ui(address, result, heads, ping_ms))
        if self.auto_running and interval_ms > 0:
            self.auto_job = self.root.after(interval_ms, self.query_server, interval_ms)

    def extract_player_heads(self, result: dict) -> list[tuple[str, str]]:
        players = result.get("players", {}).get("list")
        heads: list[tuple[str, str]] = []
        if isinstance(players, list):
            for player in players:
                if isinstance(player, dict):
                    name = player.get("name")
                    uuid = player.get("uuid")
                    if name and uuid:
                        heads.append((name, uuid.replace("-", "")))
        return heads

    def ping_server(self, result: dict) -> float | None:
        host = result.get("ip") or result.get("hostname")
        port = result.get("port") or 25565
        if not host:
            return None
        return measure_ping(host, int(port), timeout=1.0)

    def update_ui(self, address: str, result: dict, heads: list[tuple[str, str]], ping_ms: float | None) -> None:
        self.last_result = result
        self.last_heads = heads

        self.output_text.config(state="normal")
        self.output_text.delete("1.0", "end")
        self.output_text.insert("1.0", self.format_server_text(result))
        self.output_text.config(state="disabled")

        self.render_heads(heads)

        players_online = result.get("players", {}).get("online") or 0
        self.samples_players.append(players_online)
        self.samples_ping.append(ping_ms or 0)
        if len(self.samples_players) > 80:
            self.samples_players = self.samples_players[-80:]
            self.samples_ping = self.samples_ping[-80:]

        self.ping_label.config(text=(f"Ping: {int(ping_ms)} ms" if ping_ms else "Ping: -"))
        update_chart(self.chart_canvas, self.samples_players, self.samples_ping)

        current_status = "Online" if result.get("online") else "Offline"
        if self.last_status and self.last_status != current_status:
            notify("Status change", f"Server is now {current_status}")
        self.last_status = current_status

        self.add_history(address, result)
        self.set_status("Serverinformatie bijgewerkt.")

    def format_server_text(self, result: dict) -> str:
        if not result:
            return "Geen gegevens gevonden."
        if "error" in result:
            return f"Fout: {result['error']}"

        players = result.get("players", {})
        online = players.get("online")
        max_players = players.get("max")
        player_list = players.get("list")
        if isinstance(player_list, list) and player_list and isinstance(player_list[0], dict):
            player_list = [player.get("name", "?") for player in player_list]

        lines = [
            "=== Serverinfo ===",
            f"Status: {'Online' if result.get('online') else 'Offline'}",
            f"Adres: {result.get('ip', result.get('hostname', 'Onbekend'))}:{result.get('port', 'Onbekend')}",
        ]
        if online is not None and max_players is not None:
            text = f"{online}/{max_players}"
            if player_list:
                text += f" ({', '.join(player_list)})"
            lines.append(f"Players: {text}")
        elif player_list:
            lines.append(f"Players: {', '.join(player_list)}")

        lines.append(f"Version: {result.get('protocol', {}).get('name') or result.get('version', 'Onbekend')}")
        lines.append(f"Software: {result.get('software', 'Onbekend')}")

        motd = result.get("motd")
        if isinstance(motd, dict):
            motd_text = " ".join(motd.get("clean", []))
            if motd_text:
                lines.append(f"Motd: {motd_text}")

        hostname = result.get("hostname")
        if hostname and hostname != result.get("ip"):
            lines.append(f"Hostname: {hostname}")
        return "\n".join(lines)

    def render_heads(self, heads: list[tuple[str, str]]) -> None:
        for child in self.heads_container.winfo_children():
            child.destroy()
        self.head_images.clear()

        if not heads:
            return

        base_size = max(32, min(256, int(self.head_size_var.get())))
        if len(heads) <= 16:
            size = base_size
        elif len(heads) <= 32:
            size = min(base_size, 128)
        elif len(heads) <= 48:
            size = min(base_size, 96)
        else:
            size = min(base_size, 72)
        columns = min(6, len(heads)) if len(heads) <= 32 else 8
        max_items = columns * 4

        # Make columns expand to fill the available width
        for c in range(columns):
            try:
                self.heads_container.grid_columnconfigure(c, weight=1)
            except Exception:
                pass

        for index, (name, uuid) in enumerate(heads[:max_items]):
            row = (index // columns) * 2
            col = index % columns

            card = tk.Frame(self.heads_container, padx=4, pady=4, bg="#f6f6f6")
            card.grid(row=row, column=col, sticky="nsew", padx=4, pady=4)

            placeholder = tk.Label(
                card,
                text="Laden...",
                bg="#e8e8e8",
                relief="ridge",
                bd=1,
            )
            placeholder.pack(fill="both", expand=True)

            name_label = tk.Label(card, text=name, wraplength=size, anchor="center")
            name_label.pack(fill="x", pady=(4, 0))

            threading.Thread(target=self.load_head_image, args=(name, placeholder, size), daemon=True).start()

    def load_head_image(self, name: str, placeholder: tk.Label, size: int) -> None:
        photo = get_avatar_image(name, size)
        self.root.after(0, lambda: self.apply_head_image(placeholder, photo))

    def apply_head_image(self, placeholder: tk.Label, photo: tk.PhotoImage | None) -> None:
        if photo:
            placeholder.config(image=photo, text="")
            placeholder.image = photo
            self.head_images.append(photo)

    def add_history(self, server: str, result: dict) -> None:
        record = {"server": server, "time": int(time.time()), "online": bool(result.get("online"))}
        history = self.history_data.get("history", [])
        history = [item for item in history if item.get("server") != server]
        history.insert(0, record)
        self.history_data["history"] = history[:200]
        save_history(self.history_data)

    def toggle_favorite(self) -> None:
        server = self.address_var.get().strip()
        if not server:
            messagebox.showwarning("Favoriet", "Voer eerst een serveradres in.")
            return
        favorites = self.history_data.get("favorites", [])
        if server in favorites:
            favorites.remove(server)
            notify("Favoriet", f"{server} verwijderd uit favorieten.")
        else:
            favorites.insert(0, server)
            notify("Favoriet", f"{server} toegevoegd aan favorieten.")
        self.history_data["favorites"] = favorites[:200]
        save_history(self.history_data)

    def open_history_window(self) -> None:
        window = tk.Toplevel(self.root)
        window.title("Geschiedenis / Favorieten")
        window.geometry("420x420")

        container = tk.Frame(window, padx=8, pady=8)
        container.pack(fill="both", expand=True)

        tk.Label(container, text="Favorieten:", font=(None, 10, "bold")).pack(anchor="w")
        for server in self.history_data.get("favorites", []):
            tk.Button(container, text=server, anchor="w", command=lambda s=server: self.select_history(s, window)).pack(fill="x", pady=1)

        tk.Label(container, text="Geschiedenis:", font=(None, 10, "bold")).pack(anchor="w", pady=(8, 0))
        for entry in self.history_data.get("history", []):
            server = entry.get("server")
            status_text = "online" if entry.get("online") else "offline"
            tk.Button(container, text=f"{server} — {status_text}", anchor="w", command=lambda s=server: self.select_history(s, window)).pack(fill="x", pady=1)

    def select_history(self, server: str, window: tk.Toplevel) -> None:
        window.destroy()
        self.address_var.set(server)
        self.query_server()

    def open_raw_json(self) -> None:
        show_raw_json(self.last_result)

    def export_csv(self) -> None:
        if not self.last_result:
            messagebox.showwarning("Export", "Geen data om te exporteren")
            return
        path = filedialog.asksaveasfilename(defaultextension=".csv", filetypes=[("CSV files", "*.csv")])
        if not path:
            return
        if export_players_csv(self.last_result, Path(path)):
            notify("Export", f"CSV opgeslagen als {path}")
        else:
            messagebox.showerror("Export error", "Kon CSV niet opslaan")

    def download_avatars(self) -> None:
        if not self.last_heads:
            messagebox.showwarning("Download", "Geen spelers beschikbaar")
            return
        dest = AVATAR_DIR / self.address_var.get().replace(":", "_")
        size = max(32, min(256, int(self.head_size_var.get())))
        threading.Thread(target=self.download_avatars_thread, args=(self.last_heads, dest, size), daemon=True).start()

    def download_avatars_thread(self, heads: list[tuple[str, str]], dest: Path, size: int) -> None:
        count = download_avatar_files(heads, dest, size)
        notify("Download voltooid", f"{count} avatars opgeslagen in {dest}")

    def toggle_auto_refresh(self) -> None:
        if not self.auto_running:
            self.auto_running = True
            self.auto_button.config(text="Stop")
            interval = max(1, int(self.interval_spin.get())) * 1000
            self.query_server(interval)
        else:
            self.auto_running = False
            self.auto_button.config(text="Start")
            if self.auto_job:
                try:
                    self.root.after_cancel(self.auto_job)
                except Exception:
                    pass
                self.auto_job = None


def main() -> None:
    root = tk.Tk()
    MinecraftStatusApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()
