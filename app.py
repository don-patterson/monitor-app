import glob
import os
import subprocess
from flask import Flask, render_template, request, redirect, url_for

app = Flask(__name__)

DOWNLOADS_DIR = "/var/lib/transmission-daemon/downloads"

COMMANDS = {
    "disk": ["df", "-h", "--output=source,size,used,avail,pcent,target", "-x", "tmpfs", "-x", "devtmpfs"],
    "uptime": ["uptime", "-p"],
    "memory": ["free", "-h"],
    "cpu_temp": ["cat", "/sys/class/thermal/thermal_zone0/temp"],
}


def run(cmd):
    try:
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=5)
        return result.stdout.strip()
    except Exception as e:
        return f"Error: {e}"


def get_stats():
    disk_raw = run(COMMANDS["disk"])
    disk_lines = disk_raw.splitlines()
    print("Disk command output:")
    disk_table = []
    if len(disk_lines) > 1:
        headers = disk_lines[0].split()
        # "Mounted on" is two words; rejoin so header count matches data columns
        if len(headers) >= 2 and headers[-2] == "Mounted" and headers[-1] == "on":
            headers = headers[:-2] + ["Mounted on"]
        for line in disk_lines[1:]:
            parts = line.split(None, len(headers) - 1)
            if len(parts) == len(headers):
                disk_table.append(dict(zip(headers, parts)))

    uptime = run(COMMANDS["uptime"])

    mem_lines = run(COMMANDS["memory"]).splitlines()
    mem = {}
    for line in mem_lines:
        if line.startswith("Mem:"):
            parts = line.split()
            mem = {"total": parts[1], "used": parts[2], "free": parts[3], "available": parts[6] if len(parts) > 6 else "—"}

    temp = None
    raw_temp = run(COMMANDS["cpu_temp"])
    if raw_temp and not raw_temp.startswith("Error"):
        try:
            temp = f"{int(raw_temp) / 1000:.1f} °C"
        except ValueError:
            pass

    downloads = []
    dl_files = sorted(glob.glob(os.path.join(DOWNLOADS_DIR, "*")))
    if dl_files:
        du_raw = run(["du", "-sh", "--"] + dl_files)
        if du_raw and not du_raw.startswith("Error"):
            for line in du_raw.splitlines():
                parts = line.split(None, 1)
                if len(parts) == 2:
                    size, path = parts
                    downloads.append({
                        "name": os.path.basename(path),
                        "path": path,
                        "size": size,
                        "is_dir": os.path.isdir(path),
                    })

    return {"disk": disk_table, "uptime": uptime, "mem": mem, "temp": temp, "downloads": downloads, "downloads_dir": DOWNLOADS_DIR}


@app.route("/")
def index():
    stats = get_stats()
    return render_template("index.html", stats=stats)


@app.route("/delete", methods=["POST"])
def delete_file():
    path = request.form.get("path", "")
    # Resolve to canonical paths to prevent traversal attacks
    real_path = os.path.realpath(os.path.abspath(path))
    real_downloads = os.path.realpath(os.path.abspath(DOWNLOADS_DIR))
    # Only allow deletion of direct children of DOWNLOADS_DIR
    if not real_path.startswith(real_downloads + os.sep) or real_path == real_downloads:
        return "Forbidden", 403
    subprocess.run(["rm", "-rf", "--", real_path], timeout=30)
    return redirect(url_for("index"))


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000, debug=False)
