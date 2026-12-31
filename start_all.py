#!/usr/bin/env python3
"""SmartVoyage 七个服务的交互式一键启动器（仅使用 Python 标准库）。

在 SmartVoyage 项目根目录，用已配置好的项目环境运行：

    python start_all.py

启动顺序：
    票务 MCP (8001) -> 天气 MCP (8002) -> 行程 MCP (8003)
    -> 票务 A2A (5006) -> 天气 A2A (5005) -> 行程 A2A (5007)
    -> 主 API (8080)

常用选项：
    python start_all.py --check                 # 只检查文件、解释器和端口，不启动
    python start_all.py --open-browser          # 全部就绪后打开网页
    python start_all.py --python "D:\\env\\python.exe"
    python start_all.py --project-root "D:\\path\\to\\SmartVoyage"

运行期间会汇总显示七个程序的输出。按 Ctrl+C 可停止本次启动的全部服务。
"""

from __future__ import annotations

import argparse
import os
import socket
import subprocess
import sys
import threading
import time
import webbrowser
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Sequence, Tuple


SCRIPT_PATH = Path(__file__).resolve()
DEFAULT_PROJECT_ROOT = SCRIPT_PATH.parent
PRINT_LOCK = threading.Lock()


@dataclass(frozen=True)
class Service:
    key: str
    label: str
    script: str
    port: int


# 顺序就是启动顺序：MCP 先于调用它们的 A2A，A2A 先于主 API。
SERVICES: Tuple[Service, ...] = (
    Service("mcp_ticket", "票务MCP", "mcp_server/mcp_ticket_server.py", 8001),
    Service("mcp_weather", "天气MCP", "mcp_server/mcp_weather_server.py", 8002),
    Service("mcp_trip", "行程MCP", "mcp_server/mcp_trip_server.py", 8003),
    Service("a2a_ticket", "票务A2A", "a2a_server/ticket_server.py", 5006),
    Service("a2a_weather", "天气A2A", "a2a_server/weather_server.py", 5005),
    Service("a2a_trip", "行程A2A", "a2a_server/trip_server.py", 5007),
    Service("api", "主API", "api_server.py", 8080),
)

# 这些是七个程序依赖的外部服务，不属于启动器负责启动的七个进程。
DEPENDENCIES: Tuple[Tuple[str, int], ...] = (
    ("MySQL", 3306),
    ("Milvus", 19530),
)


class LauncherError(RuntimeError):
    """可以直接展示给使用者的启动错误。"""


@dataclass
class RunningService:
    service: Service
    process: subprocess.Popen
    output_thread: threading.Thread


def emit(message: str = "") -> None:
    """线程安全地向主控制台输出一行。"""
    with PRINT_LOCK:
        print(message, flush=True)


def is_port_open(port: int, host: str = "127.0.0.1", timeout: float = 0.25) -> bool:
    """仅探测本机 TCP 端口是否可以建立连接。"""
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


def resolve_project_root(value: Optional[str]) -> Path:
    if value:
        return Path(value).expanduser().resolve()
    for candidate in (SCRIPT_PATH.parent, DEFAULT_PROJECT_ROOT):
        if (candidate / "api_server.py").is_file():
            return candidate.resolve()
    return SCRIPT_PATH.parent


def resolve_python(value: Optional[str]) -> Path:
    """优先使用命令行指定值，其次是当前启动器所用的解释器。"""
    if value:
        path = Path(value).expanduser()
        if path.is_file():
            return path.resolve()
        raise LauncherError(f"找不到指定的 Python 解释器：{value}")
    if not sys.executable:
        raise LauncherError("无法确定当前 Python 解释器，请用 --python 指定 python.exe。")
    return Path(sys.executable).resolve()


def validate(
    project_root: Path,
    python_exe: Path,
    startup_timeout: float,
) -> List[Service]:
    """在启动任何子进程前完成全部检查，避免只启动了一半。"""
    if not project_root.is_dir():
        raise LauncherError(f"项目目录不存在：{project_root}")
    if not python_exe.is_file():
        raise LauncherError(f"Python 解释器不存在：{python_exe}")
    if startup_timeout <= 0:
        raise LauncherError("--startup-timeout 必须大于 0。")

    missing = [
        str(project_root / service.script)
        for service in SERVICES
        if not (project_root / service.script).is_file()
    ]
    if missing:
        raise LauncherError(
            "以下程序文件不存在：\n  - " + "\n  - ".join(missing)
        )

    occupied = [service for service in SERVICES if is_port_open(service.port)]
    if occupied:
        details = "\n".join(
            f"  - {service.label}：端口 {service.port}" for service in occupied
        )
        raise LauncherError(
            "以下端口已有程序在监听，请先关闭旧进程，避免重复启动或端口冲突：\n"
            + details
        )
    return list(SERVICES)


def child_environment(project_root: Path) -> Dict[str, str]:
    """让原项目里的两种导入方式都能工作，且不修改系统环境。"""
    env = os.environ.copy()
    # 子进程无论当前工作目录在哪里，都以项目根目录作为模块搜索路径。
    entries = [str(project_root)]
    old_pythonpath = env.get("PYTHONPATH")
    if old_pythonpath:
        entries.append(old_pythonpath)
    env["PYTHONPATH"] = os.pathsep.join(dict.fromkeys(entries))
    env["PYTHONUNBUFFERED"] = "1"
    env["PYTHONUTF8"] = "1"
    env["PYTHONIOENCODING"] = "utf-8"
    return env


def stream_output(service: Service, stream) -> None:
    """把子进程输出逐行加上服务名；持续读取也能防止管道写满导致子进程卡死。"""
    try:
        for raw_line in iter(stream.readline, ""):
            line = raw_line.rstrip("\r\n")
            if line:
                emit(f"[{service.label}] {line}")
    except (OSError, ValueError):
        # 启动器停止服务时会关闭管道，此时读取线程正常结束即可。
        pass


def launch_one(
    service: Service,
    project_root: Path,
    python_exe: Path,
    env: Dict[str, str],
) -> RunningService:
    emit(
        f"[启动] {service.label:<6} -> 127.0.0.1:{service.port}  "
        f"({service.script})"
    )
    creation_kwargs = {}
    if os.name == "nt":
        # 新进程组避免终端的 Ctrl+C 直接打断子进程，由父进程有序清理。
        creation_kwargs["creationflags"] = subprocess.CREATE_NEW_PROCESS_GROUP
    else:
        creation_kwargs["start_new_session"] = True

    try:
        process = subprocess.Popen(
            [str(python_exe), "-u", str(project_root / service.script)],
            cwd=str(project_root),
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
            bufsize=1,
            **creation_kwargs,
        )
    except OSError as exc:
        raise LauncherError(f"{service.label} 无法启动：{exc}") from exc

    reader = threading.Thread(
        target=stream_output,
        args=(service, process.stdout),
        name=f"log-{service.key}",
        daemon=True,
    )
    reader.start()
    return RunningService(service=service, process=process, output_thread=reader)


def wait_until_ready(running: RunningService, timeout: float) -> None:
    """等待端口开始监听；期间若进程退出，则立即报告错误。"""
    service = running.service
    process = running.process
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if process.poll() is not None:
            raise LauncherError(
                f"{service.label} 在端口 {service.port} 就绪前退出"
                f"（退出码 {process.returncode}）。请查看上方带 [{service.label}] 的日志。"
            )
        if is_port_open(service.port):
            # 端口可能刚由子进程打开，再确认一次该子进程还活着。
            time.sleep(0.15)
            if process.poll() is None:
                emit(f"[就绪] {service.label:<6} 127.0.0.1:{service.port}")
                return
        time.sleep(0.2)
    raise LauncherError(
        f"等待 {service.label} 就绪超时（{timeout:g} 秒，端口 {service.port}）。"
        "可查看上方日志，或用 --startup-timeout 增大等待时间。"
    )


def stop_all(running_services: Iterable[RunningService], grace_seconds: float = 5.0) -> None:
    """先请求子进程退出，超时后强制结束，并等待日志线程收尾。"""
    services = list(running_services)
    alive = [item for item in services if item.process.poll() is None]
    for item in alive:
        try:
            item.process.terminate()
        except OSError:
            pass

    deadline = time.monotonic() + grace_seconds
    for item in alive:
        remaining = max(0.0, deadline - time.monotonic())
        try:
            item.process.wait(timeout=remaining)
        except subprocess.TimeoutExpired:
            try:
                item.process.kill()
            except OSError:
                pass

    for item in alive:
        try:
            item.process.wait(timeout=2.0)
        except subprocess.TimeoutExpired:
            pass

    for item in services:
        item.output_thread.join(timeout=1.0)


def report_dependencies() -> None:
    unavailable = [
        f"{name} (端口 {port})" for name, port in DEPENDENCIES if not is_port_open(port)
    ]
    if unavailable:
        emit(
            "[提示] 暂未检测到依赖服务："
            + "、".join(unavailable)
            + "。如果它们未在运行，相关程序可能在初始化时退出。"
        )
        emit("[提示] 启动器只负责这七个程序，不会自动启动数据库或向量库。")


def monitor(running_services: Sequence[RunningService]) -> None:
    """所有服务就绪后持续看护；任一服务异常退出就停止整套服务。"""
    while True:
        for item in running_services:
            code = item.process.poll()
            if code is not None:
                raise LauncherError(
                    f"{item.service.label} 已退出（退出码 {code}）。"
                    "为避免其余服务处于不完整状态，启动器将停止所有服务。"
                )
        time.sleep(0.5)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="一键启动 SmartVoyage 的 3 个 MCP、3 个 A2A 和 1 个主 API 服务。"
    )
    parser.add_argument(
        "--project-root",
        metavar="目录",
        help="SmartVoyage 项目根目录；默认自动使用启动器所在目录或本机项目目录。",
    )
    parser.add_argument(
        "--python",
        metavar="解释器",
        help="运行七个子进程的 Python 解释器；默认使用运行本启动器的同一个解释器。",
    )
    parser.add_argument(
        "--startup-timeout",
        type=float,
        default=90.0,
        metavar="秒",
        help="每个程序等待端口就绪的最长秒数（默认 90）。",
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="只检查项目文件、解释器和端口，然后退出，不启动任何程序。",
    )
    parser.add_argument(
        "--open-browser",
        action="store_true",
        help="七个服务全部就绪后，用默认浏览器打开 http://127.0.0.1:8080。",
    )
    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        # 汇总输出统一用 UTF-8，避免 Windows 管道默认代码页把中文标签变成乱码。
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")

    args = build_parser().parse_args(argv)
    project_root = resolve_project_root(args.project_root)
    try:
        python_exe = resolve_python(args.python)
        services = validate(project_root, python_exe, args.startup_timeout)
    except LauncherError as exc:
        emit(f"[失败] {exc}")
        return 1

    emit("=" * 66)
    emit("SmartVoyage 一键启动器（共 7 个程序）")
    emit(f"项目目录：{project_root}")
    emit(f"Python：  {python_exe}")
    emit("=" * 66)
    if args.check:
        for service in services:
            emit(f"[通过] {service.label:<6} 端口 {service.port:<5} {service.script}")
        report_dependencies()
        emit("[检查完成] 文件与七个程序端口均可用，本次未启动任何进程。")
        return 0

    report_dependencies()
    env = child_environment(project_root)
    running_services: List[RunningService] = []
    exit_code = 1
    try:
        for service in services:
            item = launch_one(service, project_root, python_exe, env)
            running_services.append(item)
            wait_until_ready(item, args.startup_timeout)

        emit("-" * 66)
        emit("[全部就绪] 七个程序均已启动。")
        emit("[访问地址] http://127.0.0.1:8080")
        emit("[运行中]   保持本窗口开启；按 Ctrl+C 将停止全部七个程序。")
        emit("-" * 66)
        if args.open_browser:
            try:
                webbrowser.open("http://127.0.0.1:8080")
            except Exception as exc:  # 浏览器打不开不应影响服务继续运行
                emit(f"[提示] 自动打开浏览器失败：{exc}")
        monitor(running_services)
        exit_code = 0
    except KeyboardInterrupt:
        emit("")
        emit("[停止] 收到 Ctrl+C，正在停止本次启动的全部服务……")
        exit_code = 130
    except LauncherError as exc:
        emit(f"[失败] {exc}")
        exit_code = 1
    finally:
        if running_services:
            stop_all(running_services)
            emit("[已停止] 本次启动的服务均已结束。")
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
