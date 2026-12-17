"""Networking helpers: invite codes, LAN PIN discovery and WebSocket client."""
from __future__ import annotations

import base64
import ipaddress
import json
import math
import queue
import secrets
import socket
import threading
import time

DISCOVERY_PORT = 37020
PIN_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
TOKEN_PREFIX = "NX1."
DEFAULT_PORT = 8765


def make_pin(length=6) -> str:
    return "".join(secrets.choice(PIN_ALPHABET) for _ in range(length))


def make_game_id() -> str:
    return secrets.token_hex(3).upper()


def encode_invite(host: str, port: int, game_id: str, pin: str) -> str:
    payload = {"v": 1, "h": host, "p": int(port), "g": game_id, "n": pin}
    raw = json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8")
    token = base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")
    return TOKEN_PREFIX + token


def _decode_token(token: str):
    body = token[len(TOKEN_PREFIX):]
    pad = "=" * (-len(body) % 4)
    raw = base64.urlsafe_b64decode(body + pad)
    data = json.loads(raw.decode("utf-8"))
    if not isinstance(data, dict) or data.get("v") != 1:
        return None
    host = str(data.get("h", "")).strip()
    port = int(data.get("p", DEFAULT_PORT))
    game_id = str(data.get("g", ""))
    pin = str(data.get("n", ""))
    if not host or not (1 <= port <= 65535) or not pin:
        return None
    return {"host": host, "port": port, "game_id": game_id, "pin": pin}


def decode_invite(text: str):
    if not text:
        return None
    idx = text.find(TOKEN_PREFIX)
    if idx < 0:
        return None
    token = text[idx:]
    allowed = set("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_=.")
    end = 0
    for ch in token:
        if ch in allowed:
            end += 1
        else:
            break
    token = token[:end].rstrip(".")
    try:
        return _decode_token(token)
    except Exception:
        return None


def invite_link(token: str) -> str:
    return f"nexus-strike://join/{token}"


def get_lan_ip() -> str:
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            s.connect(("8.8.8.8", 80))
            ip = s.getsockname()[0]
            if ip and not ip.startswith("0."):
                return ip
        finally:
            s.close()
    except OSError:
        pass
    try:
        ip = socket.gethostbyname(socket.gethostname())
        if ip:
            return ip
    except OSError:
        pass
    return "127.0.0.1"


def _clean_ipv6_text(ip: str) -> str:
    return str(ip).strip().split("%", 1)[0].strip("[]")


def get_ipv6_addresses():
    """Return usable non-loopback, non-link-local IPv6 addresses on this machine."""
    found = []

    def add(raw):
        try:
            ip = _clean_ipv6_text(raw)
            addr = ipaddress.IPv6Address(ip)
        except (ValueError, TypeError):
            return
        if addr.is_loopback or addr.is_link_local or addr.is_unspecified or addr.is_multicast:
            return
        text = addr.compressed
        if text not in found:
            found.append(text)

    # Preferred outbound route (no packets are sent for a UDP connect).
    for target in ("2606:4700:4700::1111", "2001:4860:4860::8888"):
        try:
            s = socket.socket(socket.AF_INET6, socket.SOCK_DGRAM)
            try:
                s.connect((target, 80))
                add(s.getsockname()[0])
            finally:
                s.close()
        except OSError:
            pass
    try:
        for res in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET6,
                                      socket.SOCK_STREAM):
            add(res[4][0])
    except OSError:
        pass
    try:
        with open("/proc/net/if_inet6", "r", encoding="ascii") as fh:
            for line in fh:
                parts = line.split()
                if len(parts) >= 4:
                    # skip tentative / deprecated addresses when flags are present
                    flags = int(parts[4], 16) if len(parts) > 4 else 0
                    if flags & 0x40:
                        continue
                    raw = parts[0]
                    if len(raw) == 32:
                        try:
                            add(str(ipaddress.IPv6Address(bytes.fromhex(raw))))
                        except ValueError:
                            pass
    except OSError:
        pass
    return found


def clean_host(host) -> str:
    """Normalise a host/domain/IP field (strip schemes, paths and IPv6 brackets)."""
    text = str(host or "").strip()
    low = text.lower()
    if low.startswith("nexus-strike://"):
        idx = text.find(TOKEN_PREFIX)
        if idx >= 0:
            text = text[idx:]
            low = text.lower()
    if low.startswith("ws://"):
        text = text[5:]
    elif low.startswith("wss://"):
        text = text[6:]
    text = text.strip()
    if "://" in text:
        text = text.split("://", 1)[1]
    if "/" in text:
        text = text.split("/", 1)[0]
    if text.startswith("["):
        end = text.find("]")
        if end > 0:
            text = text[1:end] + text[end + 1:]
    return text.strip()


def format_host(host) -> str:
    h = clean_host(host)
    if ":" in h and not h.startswith("["):
        return f"[{h}]"
    return h


def format_hostport(host, port) -> str:
    return f"{format_host(host)}:{int(port)}"


def build_ws_uri(host, port, scheme: str = "ws") -> str:
    return f"{scheme}://{format_host(host)}:{int(port)}"


def parse_host_port(text, default_port: int = DEFAULT_PORT):
    """Parse host[:port], [ipv6]:port or a bare IPv6 literal. Returns (host, port)."""
    raw = str(text or "").strip()
    if not raw:
        return "", int(default_port)
    # Preserve an explicit scheme suffix information only for validation; the
    # client currently speaks cleartext WebSocket.
    low = raw.lower()
    if low.startswith("ws://") or low.startswith("wss://") or "://" in low:
        raw = raw.split("://", 1)[1]
    raw = raw.split("/", 1)[0].strip()
    port = int(default_port)
    if raw.startswith("["):
        end = raw.find("]")
        if end < 0:
            raise ValueError("invalid IPv6 address")
        host = raw[1:end]
        rest = raw[end + 1:]
        if rest:
            if not rest.startswith(":"):
                raise ValueError("invalid port")
            ptext = rest[1:]
            if ptext:
                port = int(ptext)
        return host, port
    if raw.count(":") == 1:
        host, ptext = raw.rsplit(":", 1)
        if ptext:
            port = int(ptext)
        return host, port
    if raw.count(":") > 1:
        # bare IPv6 literal without brackets / port
        return raw, port
    return raw, port


def resolve_advertise_host(settings) -> str:
    """Pick the host advertised in invites from online settings."""
    s = settings or {}
    domain = clean_host(s.get("public_host", ""))[:80]
    if domain:
        return domain
    family = str(s.get("online_family", "auto") or "auto").lower()
    if family == "ipv4":
        return ""
    sel = str(s.get("online_ipv6", "auto") or "auto").strip()
    if sel.lower() not in ("auto", "off", ""):
        try:
            cleaned = _clean_ipv6_text(sel)
            if ":" in cleaned and ipaddress.IPv6Address(cleaned):
                return cleaned
        except ValueError:
            pass
    elif sel.lower() != "off" or family == "ipv6":
        addrs = get_ipv6_addresses()
        if addrs:
            return addrs[0]
    return ""


def ipv6_select_options():
    """Choices for the Online settings IPv6 selector (value list)."""
    return ["auto"] + get_ipv6_addresses() + ["off"]


def ipv6_select_label(value) -> str:
    v = str(value or "auto").strip()
    if v.lower() in ("auto", ""):
        return "Auto (detected)" if get_ipv6_addresses() else "Auto (none found)"
    if v.lower() == "off":
        return "Off (IPv4 / domain)"
    if len(v) > 22:
        return v[:9] + "…" + v[-9:]
    return v


def _broadcast_addresses():
    addrs = {"255.255.255.255", "127.0.0.1"}
    ip = get_lan_ip()
    if "." in ip and not ip.startswith("127."):
        parts = ip.split(".")
        addrs.add(".".join(parts[:3] + ["255"]))
    return addrs


def bind_free_port(host="0.0.0.0") -> int:
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        s.bind((host, 0))
        return int(s.getsockname()[1])
    finally:
        s.close()


class DiscoveryResponder:
    """UDP responder so players on the LAN can join with just the PIN."""

    def __init__(self, game_id: str, pin: str, port: int, info: dict):
        self.game_id = game_id
        self.pin = pin
        self.port = port
        self.info = info
        self.stop_event = threading.Event()
        self.sock = None
        self.thread = None

    def start(self):
        try:
            s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            if hasattr(socket, "SO_REUSEPORT"):
                try:
                    s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEPORT, 1)
                except OSError:
                    pass
            s.bind(("", DISCOVERY_PORT))
            s.settimeout(0.4)
            self.sock = s
        except OSError:
            self.sock = None
            return
        self.thread = threading.Thread(target=self._loop, daemon=True)
        self.thread.start()

    def _loop(self):
        while not self.stop_event.is_set():
            try:
                data, addr = self.sock.recvfrom(512)
            except socket.timeout:
                continue
            except OSError:
                break
            try:
                text = data.decode("utf-8", errors="ignore")
            except Exception:
                continue
            if not text.startswith("NEXUS_DISCOVER"):
                continue
            wanted = text[len("NEXUS_DISCOVER"):].strip().upper()
            if wanted and wanted != self.pin.upper() and wanted != self.game_id.upper():
                continue
            reply = {
                "nexus": 1,
                "game_id": self.game_id,
                "pin": self.pin,
                "port": self.port,
                "host": self.info.get("host") or get_lan_ip(),
                "mode": self.info.get("mode", ""),
                "level": self.info.get("level", ""),
                "name": self.info.get("name", "Nexus Strike"),
            }
            try:
                self.sock.sendto(json.dumps(reply).encode("utf-8"), addr)
            except OSError:
                pass

    def stop(self):
        self.stop_event.set()
        if self.sock is not None:
            try:
                self.sock.close()
            except OSError:
                pass
        if self.thread is not None:
            self.thread.join(timeout=0.5)


def discover_by_pin(pin: str, timeout: float = 2.2):
    """Find a LAN game by its 6-character PIN. Returns invite dict or None."""
    pin = (pin or "").strip().upper()
    if not pin:
        return None
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        s.settimeout(0.25)
        s.bind(("", 0))
    except OSError:
        return None
    payload = ("NEXUS_DISCOVER " + pin).encode("utf-8")
    deadline = time.time() + timeout
    last_send = 0.0
    try:
        while time.time() < deadline:
            if time.time() - last_send > 0.55:
                last_send = time.time()
                for addr in _broadcast_addresses():
                    try:
                        s.sendto(payload, (addr, DISCOVERY_PORT))
                    except OSError:
                        pass
            try:
                data, _addr = s.recvfrom(1024)
            except socket.timeout:
                continue
            except OSError:
                break
            try:
                info = json.loads(data.decode("utf-8"))
            except Exception:
                continue
            if info.get("nexus") != 1:
                continue
            if str(info.get("pin", "")).upper() != pin:
                continue
            return {
                "host": info.get("host") or get_lan_ip(),
                "port": int(info.get("port", DEFAULT_PORT)),
                "game_id": info.get("game_id", ""),
                "pin": pin,
            }
    finally:
        try:
            s.close()
        except OSError:
            pass
    return None


# --------------------------------------------------------------------------- client
class NetClient:
    """Threaded websocket client. UI code only reads attributes / inbox."""

    def __init__(self):
        self.status = "idle"  # idle, connecting, connected, error, disconnected
        self.error = ""
        self.welcome = None
        self.ws = None
        self.ping_ms = 0
        self.inbox: queue.Queue = queue.Queue()
        self.send_q: queue.Queue = queue.Queue(maxsize=96)
        self._closing = False
        self._thread = None
        self._connected_event = threading.Event()
        self.host = ""
        self.port = 0
        self.on_voice_tx = None
        self.last_recv = 0.0

    def connect_async(self, host: str, port: int, name: str, pin: str = "", game_id: str = "",
                      character: str = "Default"):
        self.close()
        self.status = "connecting"
        self.error = ""
        self.welcome = None
        self.ping_ms = 0
        self.inbox = queue.Queue()
        self.send_q = queue.Queue(maxsize=96)
        self._closing = False
        self._connected_event = threading.Event()
        self.host = host
        self.port = int(port)
        self._thread = threading.Thread(
            target=self._run, args=(host, int(port), name, pin, game_id, character),
            daemon=True, name="net-client")
        self._thread.start()

    def _enqueue(self, msg: dict):
        try:
            self.send_q.put_nowait(msg)
        except queue.Full:
            try:
                self.send_q.get_nowait()
            except queue.Empty:
                pass
            try:
                self.send_q.put_nowait(msg)
            except queue.Full:
                pass

    def send_input(self, inp):
        if hasattr(inp, "to_net"):
            inp = inp.to_net()
        self._enqueue({"type": "input", "input": inp})

    def send_chat(self, text: str):
        self._enqueue({"type": "chat", "text": str(text)[:220]})

    def send_start(self):
        self._enqueue({"type": "start"})

    def send_switch(self):
        self._enqueue({"type": "switch"})

    def send_lobby(self):
        self._enqueue({"type": "lobby"})

    def send_voice(self, b64: str):
        self._enqueue({"type": "voice", "data": b64})

    def _run(self, host, port, name, pin, game_id, character="Default"):
        ws = None
        try:
            from websockets.sync.client import connect
            from websockets.exceptions import ConnectionClosed
            uri = build_ws_uri(host, port)
            ws = connect(uri, proxy=None, open_timeout=6.0, close_timeout=1.5,
                         max_size=2 * 1024 * 1024, compression=None, ping_interval=None)
            self.ws = ws
            ws.send(json.dumps({"type": "hello", "name": (name or "Striker")[:18],
                                "pin": pin or "", "game_id": game_id or "", "version": 1,
                                "character": character or "Default"}))
            deadline = time.time() + 8.0
            welcome = None
            while time.time() < deadline:
                try:
                    raw = ws.recv(timeout=max(0.1, deadline - time.time()))
                except TimeoutError:
                    continue
                msg = json.loads(raw)
                if msg.get("type") == "welcome":
                    welcome = msg
                    break
                if msg.get("type") == "error":
                    raise ConnectionError(msg.get("message", "Connection rejected"))
            if welcome is None:
                raise TimeoutError("Server did not respond")
            self.welcome = welcome
            self.status = "connected"
            self.last_recv = time.time()
            self._connected_event.set()
            next_ping = time.time() + 1.0
            while not self._closing:
                # flush outgoing queue
                for _ in range(12):
                    try:
                        out = self.send_q.get_nowait()
                    except queue.Empty:
                        break
                    try:
                        ws.send(json.dumps(out, separators=(",", ":")))
                    except (TypeError, ValueError):
                        continue
                now = time.time()
                if now >= next_ping:
                    next_ping = now + 1.0
                    ws.send(json.dumps({"type": "ping", "t": now}))
                try:
                    raw = ws.recv(timeout=0.008)
                except TimeoutError:
                    continue
                except ConnectionClosed as exc:
                    if not self._closing:
                        self.error = "Connection lost"
                    break
                try:
                    msg = json.loads(raw)
                except ValueError:
                    continue
                self.last_recv = time.time()
                mtype = msg.get("type")
                if mtype == "pong":
                    t = msg.get("t")
                    if isinstance(t, (int, float)):
                        self.ping_ms = max(0, int((time.time() - t) * 1000))
                elif mtype == "snapshot":
                    self.inbox.put(msg)
                elif mtype in ("chat", "voice", "error"):
                    self.inbox.put(msg)
        except Exception as exc:
            if not self._closing:
                text = str(exc) or exc.__class__.__name__
                if "refused" in text.lower():
                    text = "Connection refused - check host, port and that the server is running."
                elif "timed out" in text.lower() or "timeout" in text.lower():
                    text = "Connection timed out."
                self.error = text
                self.status = "error"
        finally:
            if ws is not None:
                try:
                    ws.close()
                except Exception:
                    pass
            self.ws = None
            self._connected_event.set()
            if not self._closing and self.status != "error":
                self.status = "disconnected"
                self.error = self.error or "Disconnected from server"
            self.inbox.put({"type": "_closed"})

    def poll(self):
        """Return queued non-snapshot messages."""
        out = []
        while True:
            try:
                out.append(self.inbox.get_nowait())
            except queue.Empty:
                break
        return out

    def close(self):
        self._closing = True
        ws = self.ws
        self.ws = None
        if ws is not None:
            try:
                ws.close()
            except Exception:
                pass
        th = self._thread
        if th is not None and th.is_alive() and th is not threading.current_thread():
            th.join(timeout=0.4)
        if self.status in ("connected", "connecting"):
            self.status = "disconnected"
        self._thread = None
