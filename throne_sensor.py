import lgpio
import time
import subprocess
import os
import socket
import json

# BCM GPIO numbers
DT_PIN = 5
SCK_PIN = 6

# Raspberry Pi 5 usually uses gpiochip4.
GPIO_CHIP = 4

# Calibrated using 1077 g object
CALIBRATION_FACTOR = 21980.0

# Weight settings
SIT_THRESHOLD_KG = 5.0
EMPTY_THRESHOLD_KG = 3.0

# Video path
VIDEO_PATH = "/home/diego/storyLand/throne.mp4"

# mpv IPC socket
MPV_SOCKET = "/tmp/throne_mpv_socket"

# Audio device.
# Start with "auto". If sound still does not work, see notes below.
AUDIO_DEVICE = "auto"


def mpv_env():
    env = os.environ.copy()
    env["DISPLAY"] = ":0"
    env["WAYLAND_DISPLAY"] = "wayland-0"
    return env


def start_mpv():
    """
    Starts ONE fullscreen mpv window and keeps it open.
    This prevents the desktop wallpaper from flashing.
    """

    if os.path.exists(MPV_SOCKET):
        os.remove(MPV_SOCKET)

    cmd = [
        "mpv",
        "--fullscreen",
        "--ontop",
        "--no-osc",
        "--no-osd-bar",
        "--no-terminal",
        "--force-window=immediate",
        "--idle=yes",
        "--keep-open=no",
        f"--input-ipc-server={MPV_SOCKET}",
        f"--audio-device={AUDIO_DEVICE}",
        "--ao=pulse,alsa",
    ]

    process = subprocess.Popen(
        cmd,
        env=mpv_env(),
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL
    )

    # Give mpv time to create the socket
    for _ in range(50):
        if os.path.exists(MPV_SOCKET):
            break
        time.sleep(0.1)

    return process


def send_mpv_command(command):
    """
    Sends a command to the already-open mpv window.
    """

    try:
        client = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        client.connect(MPV_SOCKET)

        message = json.dumps({"command": command}) + "\n"
        client.send(message.encode("utf-8"))

        client.close()

    except Exception as e:
        print("Could not send command to mpv:", e)


def show_black_screen():
    """
    Keeps the same mpv fullscreen window open, but shows black.
    This should stop the desktop from appearing.
    """
    send_mpv_command(["stop"])


def play_video():
    """
    Plays the throne video in the same fullscreen mpv window.
    Sound should play by default.
    """

    if not os.path.exists(VIDEO_PATH):
        print(f"Error: File not found at {VIDEO_PATH}")
        return

    send_mpv_command(["loadfile", VIDEO_PATH, "replace"])


def read_hx711(chip):
    timeout = 0

    while lgpio.gpio_read(chip, DT_PIN) == 1:
        time.sleep(0.001)
        timeout += 1

        if timeout > 1000:
            print("HX711 not ready. Check VCC, GND, DT, SCK, and GPIO_CHIP.")
            return None

    value = 0

    for _ in range(24):
        lgpio.gpio_write(chip, SCK_PIN, 1)
        time.sleep(0.000001)

        value = value << 1

        lgpio.gpio_write(chip, SCK_PIN, 0)
        time.sleep(0.000001)

        if lgpio.gpio_read(chip, DT_PIN):
            value += 1

    # Extra clock pulse: Channel A, gain 128
    lgpio.gpio_write(chip, SCK_PIN, 1)
    time.sleep(0.000001)
    lgpio.gpio_write(chip, SCK_PIN, 0)
    time.sleep(0.000001)

    # Convert 24-bit signed number
    if value & 0x800000:
        value -= 0x1000000

    return value


def average_reading(chip, samples=10):
    readings = []

    for _ in range(samples):
        value = read_hx711(chip)

        if value is not None:
            readings.append(value)

    if len(readings) == 0:
        return None

    return sum(readings) / len(readings)


def main():
    chip = lgpio.gpiochip_open(GPIO_CHIP)

    lgpio.gpio_claim_input(chip, DT_PIN)
    lgpio.gpio_claim_output(chip, SCK_PIN)

    mpv_process = start_mpv()
    show_black_screen()

    print("Taring sensor...")
    print("Remove all weight from the sensor.")
    time.sleep(3)

    offset = average_reading(chip, 30)

    if offset is None:
        print("Could not read from HX711 during tare.")
        return

    print("Offset:", offset)
    print("Ready.")
    print("Black screen will stay fullscreen while nobody is sitting.")
    print("Video will play when weight is above", SIT_THRESHOLD_KG, "kg")
    print()

    sitting = False

    try:
        while True:
            raw = average_reading(chip, 5)

            if raw is None:
                time.sleep(0.1)
                continue

            corrected = raw - offset
            mass_kg = corrected / CALIBRATION_FACTOR
            mass_g = mass_kg * 1000
            force_n = mass_kg * 9.81

            if abs(mass_kg) < 0.03:
                mass_kg = 0
                mass_g = 0
                force_n = 0

            print(
                f"Raw: {raw:.0f} | "
                f"Corrected: {corrected:.0f} | "
                f"Mass: {mass_kg:.3f} kg | "
                f"Mass: {mass_g:.0f} g | "
                f"Force: {force_n:.2f} N"
            )

            if mass_kg >= SIT_THRESHOLD_KG and not sitting:
                sitting = True
                print("Someone is sitting on the throne! Playing video.")
                play_video()

            elif mass_kg <= EMPTY_THRESHOLD_KG and sitting:
                sitting = False
                print("Throne is empty. Showing black screen.")
                show_black_screen()

            time.sleep(0.5)

    except KeyboardInterrupt:
        print("Stopping program.")

    finally:
        show_black_screen()

        if mpv_process is not None:
            mpv_process.terminate()

        lgpio.gpio_write(chip, SCK_PIN, 0)
        lgpio.gpiochip_close(chip)


if __name__ == "__main__":
    main()

