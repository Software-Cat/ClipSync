import sqlite3
import os
import time
import re
import pyperclip
import threading
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta

import pystray
from pystray import MenuItem as Item
from PIL import Image, ImageDraw

# ------------------------------
# Configuration
# ------------------------------
DB_PATH = os.path.expandvars(r"%localappdata%\\Microsoft\\Windows\\Notifications\\wpndatabase.db")
REGEX = re.compile(r"CLIPBOARD:(.*)")
POLL_INTERVAL = 1  # seconds
MAX_STARTUP_AGE = timedelta(minutes=5)  # Ignore clipboard notifications older than this


class ClipboardSync:
    """Encapsulates notification polling and clipboard updating logic."""

    def __init__(self):
        self.last_seen_id = None
        self.running = False

    def start(self):
        self.running = True
        threading.Thread(target=self._poll_loop, daemon=True).start()

    def stop(self):
        self.running = False

    def _poll_loop(self):
        while self.running:
            try:
                self._check_notifications()
            except Exception as e:
                print(f"[!] Error: {e}")
            time.sleep(POLL_INTERVAL)

    def _check_notifications(self):
        conn = sqlite3.connect(f"file:{DB_PATH}?mode=ro", uri=True)
        cursor = conn.cursor()
        cursor.execute("""
            SELECT Id, Payload, ArrivalTime
            FROM Notification
            ORDER BY Id DESC
            LIMIT 1
        """)
        row = cursor.fetchone()
        conn.close()
        if not row:
            return

        notif_id, payload_blob, arrival_time = row

        # Avoid reprocessing the same notification
        if notif_id == self.last_seen_id:
            return

        self.last_seen_id = notif_id

        xml_str = payload_blob.decode("utf-8", errors="ignore")
        try:
            root = ET.fromstring(xml_str)
        except ET.ParseError:
            return

        texts = [t.text for t in root.findall(".//text") if t.text]
        joined_text = " ".join(texts) if texts else ""
        match = REGEX.search(joined_text)
        if not match:
            return

        clipboard_text = match.group(1).strip()

        # Filter out old notifications at startup
        if not self._is_recent(arrival_time):
            print("[i] Skipping old notification at startup")
            return

        pyperclip.copy(clipboard_text)
        print(f"[+] Clipboard updated: {clipboard_text}")

    def _is_recent(self, arrival_time_int):
        """
        Convert Windows FILETIME (100ns intervals since Jan 1 1601) to datetime
        and check if it is within MAX_STARTUP_AGE.
        """
        windows_epoch = datetime(1601, 1, 1)
        arrival_datetime = windows_epoch + timedelta(microseconds=arrival_time_int / 10)
        age = datetime.utcnow() - arrival_datetime
        return age <= MAX_STARTUP_AGE


class TrayApp:
    """Manages the system tray icon and menu."""

    def __init__(self):
        self.sync = ClipboardSync()
        self.icon = pystray.Icon("Clipboard Sync", self._create_icon(), "Clipboard Sync",
                                 menu=pystray.Menu(
                                     Item("Quit", self.quit)
                                 ))

    def _create_icon(self):
        """Create a minimalist Windows 11-style clipboard icon (white on transparent)."""
        size = 64
        image = Image.new("RGBA", (size, size), (0, 0, 0, 0))
        draw = ImageDraw.Draw(image)

        # Draw clipboard outline
        # Rounded rectangle for clipboard body
        draw.rounded_rectangle([16, 20, 48, 52], radius=6, outline="white", width=4)
        # Small top rectangle for clipboard clip
        draw.rectangle([26, 12, 38, 20], fill="white")

        return image

    def run(self):
        print("[i] Starting clipboard sync tray app...")
        self.sync.start()
        self.icon.run()

    def quit(self, icon, item):
        print("[i] Quitting...")
        self.sync.stop()
        self.icon.stop()


if __name__ == "__main__":
    app = TrayApp()
    app.run()
