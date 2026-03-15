"""
LinuxATC — Client Windows
=========================
Connette al server LinuxATC via WebSocket:
  - Riceve WAV (voce ATC) e li riproduce
  - Cattura audio microfono e lo invia al server (STT remoto)
  - Campo testo per inviare comandi senza microfono
  - Mostra log comunicazioni in una piccola GUI tkinter

Requisiti Windows:
  pip install websockets sounddevice numpy

Avvio:
  python linuxatc_client.py --server ws://IP_SERVER:8765
"""
from __future__ import annotations
import argparse
import asyncio
import io
import json
import logging
import queue
import threading
import time
import wave
from datetime import datetime

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s — %(message)s")
logger = logging.getLogger("linuxatc.client")

try:
    import websockets
    _WS_OK = True
except ImportError:
    _WS_OK = False
    print("[ERROR] Installa websockets: pip install websockets")

try:
    import sounddevice as sd
    import numpy as np
    _AUDIO_OK = True
except ImportError:
    _AUDIO_OK = False
    print("[WARN] Installa sounddevice e numpy: pip install sounddevice numpy")

try:
    import tkinter as tk
    from tkinter import scrolledtext
    _TK_OK = True
except ImportError:
    _TK_OK = False

MIC_SAMPLE_RATE  = 16000
MIC_CHANNELS     = 1
MIC_DTYPE        = "int16"
MIC_BLOCK_SIZE   = 4096
ATC_SAMPLE_RATE  = 22050
SILENCE_THRESH   = 0.015
SILENCE_CHUNKS   = 8


class ATCClient:
    def __init__(self, server_url: str, on_log=None, on_status=None) -> None:
        self.server_url = server_url
        self.on_log = on_log or (lambda s, m: print(f"[{s}] {m}"))
        self.on_status = on_status or (lambda s: None)
        self._ws = None
        self._running = False
        self._mic_queue: queue.Queue[bytes] = queue.Queue()

    async def run(self) -> None:
        if not _WS_OK:
            self.on_log("SYS", "websockets non installato")
            return
        self._running = True
        while self._running:
            try:
                self.on_status("Connessione...")
                async with websockets.connect(
                    self.server_url,
                    ping_interval=15,
                    ping_timeout=10,
                    max_size=20 * 1024 * 1024,
                ) as ws:
                    self._ws = ws
                    self.on_status(f"Connesso — {self.server_url}")
                    self.on_log("SYS", "Connesso al server ATC")
                    await ws.send(json.dumps({"action": "ping"}))
                    mic_task = asyncio.create_task(self._mic_sender(ws))
                    async for message in ws:
                        if isinstance(message, bytes):
                            self._play_wav(message)
                        elif isinstance(message, str):
                            self._handle_event(message)
                    mic_task.cancel()
            except Exception as e:
                self.on_status("Disconnesso — riconnessione tra 3s...")
                self.on_log("SYS", f"Connessione persa: {e}")
                self._ws = None
                await asyncio.sleep(3)

    def stop(self) -> None:
        self._running = False

    async def send_text(self, text: str) -> None:
        """Invia testo al server (bypassa STT)."""
        if self._ws and text.strip():
            try:
                await self._ws.send(json.dumps({"action": "text_input", "text": text}))
                self.on_log("PILOT", text)
            except Exception as e:
                logger.warning("Send text error: %s", e)

    async def _mic_sender(self, ws) -> None:
        if not _AUDIO_OK:
            return
        buf = []
        silence_count = 0
        speaking = False

        def mic_callback(indata, frames, time_info, status):
            nonlocal silence_count, speaking
            rms = float(np.sqrt(np.mean(indata.astype(np.float32) ** 2))) / 32768
            if rms > SILENCE_THRESH:
                buf.append(indata.tobytes())
                silence_count = 0
                speaking = True
            elif speaking:
                buf.append(indata.tobytes())
                silence_count += 1
                if silence_count >= SILENCE_CHUNKS:
                    self._mic_queue.put_nowait(b"".join(buf))
                    buf.clear()
                    silence_count = 0
                    speaking = False

        stream = sd.InputStream(
            samplerate=MIC_SAMPLE_RATE, channels=MIC_CHANNELS,
            dtype=MIC_DTYPE, blocksize=MIC_BLOCK_SIZE, callback=mic_callback,
        )
        with stream:
            while True:
                try:
                    audio = await asyncio.get_event_loop().run_in_executor(
                        None, lambda: self._mic_queue.get(timeout=0.5)
                    )
                    if self._ws:
                        await ws.send(audio)
                except queue.Empty:
                    continue
                except asyncio.CancelledError:
                    break
                except Exception as e:
                    logger.warning("Mic send error: %s", e)
                    break

    def _play_wav(self, wav_bytes: bytes) -> None:
        def _play():
            try:
                if not _AUDIO_OK:
                    return
                with wave.open(io.BytesIO(wav_bytes)) as wf:
                    sr = wf.getframerate()
                    frames = wf.readframes(wf.getnframes())
                    audio = np.frombuffer(frames, dtype=np.int16).astype(np.float32) / 32768.0
                    sd.play(audio, samplerate=sr, blocking=True)
            except Exception as e:
                logger.error("Playback error: %s", e)
        threading.Thread(target=_play, daemon=True).start()

    def _handle_event(self, raw: str) -> None:
        try:
            msg = json.loads(raw)
            evt = msg.get("type", "")
            data = msg.get("data", {})
            if evt == "connected":
                self.on_log("SYS", f"Server: LinuxATC v{data.get('version', '?')}")
            elif evt == "atc_log":
                self.on_log("ATC", data.get("text", ""))
            elif evt == "pilot_log":
                self.on_log("PIL", data.get("text", ""))
            elif evt == "phase_change":
                self.on_log("SYS", f"Fase: {data.get('old')} → {data.get('new')}")
            elif evt == "airport_detected":
                self.on_log("SYS", f"Aeroporto: {data.get('icao')} — {data.get('name')}")
        except Exception:
            pass


class ATCClientGUI:
    def __init__(self, server_url: str) -> None:
        self.server_url = server_url
        self.client = ATCClient(
            server_url,
            on_log=self._append_log,
            on_status=self._set_status,
        )
        self._loop = None
        self._build_gui()

    def _build_gui(self) -> None:
        self.root = tk.Tk()
        self.root.title("LinuxATC Client")
        self.root.geometry("680x540")
        self.root.configure(bg="#1a1a2e")
        self.root.resizable(True, True)

        # Header
        header = tk.Frame(self.root, bg="#16213e", pady=8)
        header.pack(fill="x")
        tk.Label(header, text="✈  LinuxATC", font=("Consolas", 16, "bold"),
                 fg="#00d4ff", bg="#16213e").pack(side="left", padx=12)
        self._status_var = tk.StringVar(value="Disconnesso")
        tk.Label(header, textvariable=self._status_var, font=("Consolas", 10),
                 fg="#888", bg="#16213e").pack(side="right", padx=12)

        # Server input
        conn_frame = tk.Frame(self.root, bg="#1a1a2e", pady=6)
        conn_frame.pack(fill="x", padx=12)
        tk.Label(conn_frame, text="Server:", fg="#aaa", bg="#1a1a2e",
                 font=("Consolas", 10)).pack(side="left")
        self._url_var = tk.StringVar(value=self.server_url)
        tk.Entry(conn_frame, textvariable=self._url_var, font=("Consolas", 10),
                 bg="#0f3460", fg="white", insertbackground="white",
                 width=32, relief="flat").pack(side="left", padx=6)
        self._conn_btn = tk.Button(
            conn_frame, text="Connetti", font=("Consolas", 10),
            bg="#00d4ff", fg="#000", relief="flat", padx=8,
            command=self._toggle_connect
        )
        self._conn_btn.pack(side="left")

        # Log
        log_frame = tk.Frame(self.root, bg="#1a1a2e")
        log_frame.pack(fill="both", expand=True, padx=12, pady=(4, 0))
        tk.Label(log_frame, text="Comunicazioni", fg="#555", bg="#1a1a2e",
                 font=("Consolas", 9)).pack(anchor="w")
        self._log = scrolledtext.ScrolledText(
            log_frame, font=("Consolas", 10), bg="#0d1117", fg="#c9d1d9",
            insertbackground="white", relief="flat", state="disabled", wrap="word",
        )
        self._log.pack(fill="both", expand=True)
        self._log.tag_config("ATC",   foreground="#3fb950")
        self._log.tag_config("PILOT", foreground="#58a6ff")
        self._log.tag_config("SYS",   foreground="#8b949e")

        # Campo testo trasmissione
        tx_frame = tk.Frame(self.root, bg="#16213e", pady=6)
        tx_frame.pack(fill="x", padx=12, pady=(4, 0))
        tk.Label(tx_frame, text="PTT:", fg="#aaa", bg="#16213e",
                 font=("Consolas", 10)).pack(side="left")
        self._tx_var = tk.StringVar()
        self._tx_entry = tk.Entry(
            tx_frame, textvariable=self._tx_var, font=("Consolas", 11),
            bg="#0f3460", fg="white", insertbackground="white",
            relief="flat", width=44
        )
        self._tx_entry.pack(side="left", padx=6)
        self._tx_entry.bind("<Return>", self._send_text)
        tk.Button(
            tx_frame, text="Invia ↵", font=("Consolas", 10),
            bg="#238636", fg="white", relief="flat", padx=8,
            command=self._send_text
        ).pack(side="left")

        # Footer
        footer = tk.Frame(self.root, bg="#16213e", pady=4)
        footer.pack(fill="x")
        tk.Label(
            footer,
            text="🎤 Mic attivo" if _AUDIO_OK else "⚠ Audio non disponibile — pip install sounddevice numpy",
            fg="#3fb950" if _AUDIO_OK else "#f85149",
            bg="#16213e", font=("Consolas", 9)
        ).pack(side="left", padx=12)
        tk.Label(footer, text="Premi Invio o clicca Invia per trasmettere testo",
                 fg="#555", bg="#16213e", font=("Consolas", 9)).pack(side="right", padx=12)

        self.root.protocol("WM_DELETE_WINDOW", self._on_close)

    def _send_text(self, event=None) -> None:
        text = self._tx_var.get().strip()
        if not text or self._loop is None:
            return
        self._tx_var.set("")
        asyncio.run_coroutine_threadsafe(self.client.send_text(text), self._loop)

    def _toggle_connect(self) -> None:
        if self._loop is None:
            self.server_url = self._url_var.get().strip()
            self.client.server_url = self.server_url
            self._conn_btn.config(text="Disconnetti", bg="#f85149")
            self._start_client_thread()
        else:
            self.client.stop()
            self._conn_btn.config(text="Connetti", bg="#00d4ff")
            self._loop = None
            self._set_status("Disconnesso")

    def _start_client_thread(self) -> None:
        def _run():
            self._loop = asyncio.new_event_loop()
            asyncio.set_event_loop(self._loop)
            try:
                self._loop.run_until_complete(self.client.run())
            finally:
                self._loop.close()
                self._loop = None
        threading.Thread(target=_run, daemon=True).start()

    def _append_log(self, speaker: str, message: str) -> None:
        ts = datetime.now().strftime("%H:%M:%S")
        self._log.config(state="normal")
        self._log.insert("end", f"{ts}  ", "SYS")
        tag = speaker if speaker in ("ATC", "PILOT", "SYS") else "SYS"
        self._log.insert("end", f"{speaker:<6} ", tag)
        self._log.insert("end", f"{message}\n")
        self._log.see("end")
        self._log.config(state="disabled")

    def _set_status(self, status: str) -> None:
        self._status_var.set(status)

    def _on_close(self) -> None:
        self.client.stop()
        self.root.destroy()

    def run(self) -> None:
        self.root.mainloop()


async def run_headless(server_url: str) -> None:
    print(f"LinuxATC Client — connessione a {server_url}")
    print("Ctrl+C per uscire\n")
    client = ATCClient(server_url)
    await client.run()


def main() -> None:
    parser = argparse.ArgumentParser(description="LinuxATC Windows Client")
    parser.add_argument("--server", default="ws://localhost:8765")
    parser.add_argument("--headless", action="store_true")
    args = parser.parse_args()
    if args.headless or not _TK_OK:
        asyncio.run(run_headless(args.server))
    else:
        gui = ATCClientGUI(args.server)
        gui.run()


if __name__ == "__main__":
    main()
