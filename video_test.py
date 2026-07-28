import subprocess
import os

# Your video path
VIDEO_PATH = "/home/diego/storyLand/test.mp4"

def play_video(path):
    # Check if file exists
    if not os.path.exists(path):
        print(f"Error: File not found at {path}")
        return

    # We tell the command to target the local display
    # 'fs' stands for fullscreen
    # 'vdpau' or 'gpu' helps with Pi 5 hardware acceleration
    cmd = [
        "mpv",
        "--fullscreen",
        "--ontop",
        "--no-osc",        # Hides the on-screen controller
        "--no-osd-bar",    # Hides the volume/progress bar
        path
    ]

    # Environment variables to force it onto the HDMI output
    env = os.environ.copy()
    env["DISPLAY"] = ":0"
    env["WAYLAND_DISPLAY"] = "wayland-0"

    try:
        print(f"Playing: {path}")
        subprocess.run(cmd, env=env)
    except Exception as e:
        print(f"An error occurred: {e}")

if __name__ == "__main__":
    play_video(VIDEO_PATH)
