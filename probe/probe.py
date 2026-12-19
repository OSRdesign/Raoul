"""Host side of the hardware probe: python probe.py COM37 outdir cmd [cmd ...]"""
import base64, pathlib, sys, time
import serial

port, out = sys.argv[1], pathlib.Path(sys.argv[2])
out.mkdir(exist_ok=True)
s = serial.Serial()
s.port, s.baudrate, s.timeout = port, 115200, 2
s.dtr, s.rts = True, False
s.open()
s.set_buffer_size(rx_size=1 << 20)
time.sleep(0.3)
s.reset_input_buffer()


def run(cmd, limit=40):
    s.write((cmd + "\n").encode())
    img, size, end = bytearray(), 0, time.time() + limit
    while time.time() < end:
        line = s.readline().decode("latin1").strip()
        if line.startswith("B "):
            img += base64.b64decode(line[2:])
        elif line == "OK":
            break
        elif line:
            print(line, flush=True)
            if line.startswith("IMG "):
                size = int(line.split()[2])
    else:
        print(f"TIMEOUT on {cmd}")
    if size:
        p = out / f"{cmd}.jpg"
        p.write_bytes(img)
        ok = len(img) == size and img[:2] == b"\xff\xd8"
        print(f"saved {p} {len(img)}/{size} bytes {'ok' if ok else 'DAMAGED'}")


for c in sys.argv[3:]:
    print(f"> {c}")
    run(c)
s.close()
