import lgpio
import time
import subprocess
import os
import signal

# BCM GPIO numbers
DT_PIN = 5       # HX711 DT / DOUT
SCK_PIN = 6      # HX711 SCK / PD_SCK

# Raspberry Pi 5 usually uses gpiochip4.
# If it does not work, change this to 0.
GPIO_CHIP = 4

# Calibrated using 1077 g object:
CALIBRATION_FACTOR = 21980.0

# Kid sitting threshold
SIT_THRESHOLD_KG = 20.0

# Lower threshold to avoid flickering when weight moves a little
EMPTY_THRESHOLD_KG = 15.0

# Your video path
VIDEO_PATH = "/home/diego/storyLand/test.mp4"


def mpv_env():
    env = os.environ.copy()
    env["DISPLAY"] = ":0"
    env["WAYLAND_DISPLAY"] = "wayland-0"
    return env


def start_black_screen():
    """
    Shows a fullscreen black screen using mpv.
    """
    cmd = [
        "mpv",
        "--fullscreen",
        "--ontop",
        "--no-osc",
        "--no-osd-bar",
        "--really-quiet",
        "--loop-file=inf",
        "av://lavfi:color=c=black:s=1920x1080:r=1"
    ]

    return subprocess.Popen(
        cmd,
        env=mpv_env(),
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL
    )


def start_video():
    """
    Plays the throne video fullscreen.
    Sound is included by default.
    """
    if not os.path.exists(VIDEO_PATH):
        print(f"Error: File not found at {VIDEO_PATH}")
        return None

    cmd = [
        "mpv",
        "--fullscreen",
        "--ontop",
        "--no-osc",
        "--no-osd-bar",
        "--force-window=yes",
        VIDEO_PATH
    ]

    return subprocess.Popen(cmd, env=mpv_env())


def stop_process(process):
    if process is not None and process.poll() is None:
        process.terminate()

        try:
            process.wait(timeout=2)
        except subprocess.TimeoutExpired:
            process.kill()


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

    black_process = None
    video_process = None

    print("Taring sensor...")
    print("Remove all weight from the sensor.")
    time.sleep(3)

    offset = average_reading(chip, 30)

    if offset is None:
        print("Could not read from HX711 during tare.")
        return

    print("Offset:", offset)
    print("Ready.")
    print("Black screen will show while nobody is sitting.")
    print("Video will play when weight is above", SIT_THRESHOLD_KG, "kg")
    print()

    sitting = False

    # Start with black screen
    black_process = start_black_screen()

    try:
        while True:
            raw = average_reading(chip, 15)

            if raw is None:
                time.sleep(0.5)
                continue

            corrected = raw - offset
            mass_kg = corrected / CALIBRATION_FACTOR
            mass_g = mass_kg * 1000
            force_n = mass_kg * 9.81

            # Clean tiny noise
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

            # Someone sits
            if mass_kg >= SIT_THRESHOLD_KG and not sitting:
                sitting = True
                print("Someone is sitting on the throne! Playing video.")

                stop_process(black_process)
                black_process = None

                video_process = start_video()

            # Person gets off
            elif mass_kg <= EMPTY_THRESHOLD_KG and sitting:
                sitting = False
                print("Throne is empty. Showing black screen.")

                stop_process(video_process)
                video_process = None

                black_process = start_black_screen()

            # If video ended while they are still sitting, start black or replay
            if sitting and video_process is not None and video_process.poll() is not None:
                print("Video finished.")

                # Option 1: show black after video finishes
                video_process = None
                black_process = start_black_screen()

                # If you want the video to loop while they sit,
                # replace the 3 lines above with:
                # video_process = start_video()

            time.sleep(0.5)

    except KeyboardInterrupt:
        print("Stopping program.")

    finally:
        stop_process(video_process)
        stop_process(black_process)

        lgpio.gpio_write(chip, SCK_PIN, 0)
        lgpio.gpiochip_close(chip)


if __name__ == "__main__":
    main()
