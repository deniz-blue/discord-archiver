import shlex
from pathlib import Path

UNIT_NAME = "discord-archiver"


def service_unit(command, environment_file):
    exec_start = shlex.join(map(str, command)).replace("%", "%%")
    return (f"[Unit]\nDescription=Run due discord-archiver rules\n\n"
            f"[Service]\nType=oneshot\nEnvironmentFile={environment_file}\nExecStart={exec_start}\n")


def timer_unit():
    return ("[Unit]\nDescription=Check discord-archiver rules every minute\n\n"
            "[Timer]\nOnCalendar=*:*:00\nRandomizedDelaySec=10\nPersistent=true\n\n"
            "[Install]\nWantedBy=timers.target\n")


def write_units(config_home, command):
    folder = Path(config_home) / "systemd" / "user"
    folder.mkdir(parents=True, exist_ok=True)
    environment_file = Path(config_home) / "discord-archiver" / "env"
    service, timer = folder / f"{UNIT_NAME}.service", folder / f"{UNIT_NAME}.timer"
    service.write_text(service_unit(command, environment_file))
    timer.write_text(timer_unit())
    return service, timer, environment_file
