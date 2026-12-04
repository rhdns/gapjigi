"""떠 있는 서버 화면을 Edge 헤드리스로 찍는다. 사용: python tests/shot.py URL 출력.png [가로] [세로]"""
import subprocess
import sys

EDGE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
url, out = sys.argv[1], sys.argv[2]
w = sys.argv[3] if len(sys.argv) > 3 else "1100"
h = sys.argv[4] if len(sys.argv) > 4 else "2400"
subprocess.run([EDGE, "--headless=new", "--disable-gpu", "--hide-scrollbars", f"--window-size={w},{h}",
                "--virtual-time-budget=15000", f"--screenshot={out}", url], capture_output=True, timeout=120)
print(out)
