import flet as ft
import socket
import threading
import subprocess
import platform
import json
import struct
import time
from datetime import datetime
from concurrent.futures import ThreadPoolExecutor

# ==========================================
# 核心逻辑类 (Core Logic)
# ==========================================

class NetworkTools:
    PORTS_TO_TEST = [
        {"name": "PING 测试", "port": 0, "desc": "检测 IP 是否可达"},
        {"name": "状态 API", "port": 19204, "desc": "查询状态"},
        {"name": "控制 API", "port": 19205, "desc": "开环控制"},
        {"name": "导航 API", "port": 19206, "desc": "导航指令"},
        {"name": "配置 API", "port": 19207, "desc": "参数设置"},
        {"name": "其他 API", "port": 19210, "desc": "杂项"},
        {"name": "推送 API", "port": 19301, "desc": "主动推送"},
    ]

    @staticmethod
    def ping_host(ip):
        """执行 ping 测试 (跨平台适配)"""
        try:
            # Android/Linux 使用 -c, Windows 使用 -n
            # Android 上的 Pydroid3 可能需要 root 才能 ping, 或者使用 os.system
            # 这里尝试通用方法
            system_type = platform.system().lower()
            param = '-n' if 'windows' in system_type else '-c'
            
            # 5秒超时
            command = ['ping', param, '1', '-w', '1000' if 'windows' in system_type else '1', ip]
            
            # 注意: 在某些 Android 环境中 subprocess 可能受限
            result = subprocess.run(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=2)
            return result.returncode == 0
        except Exception:
            return False

    @staticmethod
    def check_port(ip, port):
        """TCP 端口连通性检查"""
        if port == 0:
            return NetworkTools.ping_host(ip)
            
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.settimeout(1.5)  # 1.5秒超时
        result = False
        try:
            res = sock.connect_ex((ip, port))
            if res == 0:
                result = True
        except Exception:
            pass
        finally:
            sock.close()
        return result

# ==========================================
# 推送监听客户端 (Push Client)
# ==========================================

class PushClient:
    def __init__(self, ip, port, on_message, on_status_change, on_log):
        self.ip = ip
        self.port = port
        self.on_message = on_message       # 回调: (data_dict)
        self.on_status_change = on_status_change # 回调: (is_connected, msg)
        self.on_log = on_log               # 回调: (level, msg)
        
        self.socket = None
        self.is_connected = False
        self.thread = None
        self.stop_event = threading.Event()

    def connect(self):
        if self.is_connected:
            return
            
        self.stop_event.clear()
        self.thread = threading.Thread(target=self._run_loop, daemon=True)
        self.thread.start()

    def disconnect(self):
        self.stop_event.set()
        self.is_connected = False
        if self.socket:
            try:
                self.socket.close()
            except:
                pass
        self.on_status_change(False, "已断开")

    def _run_loop(self):
        try:
            self.on_log("INFO", f"正在连接 {self.ip}:{self.port}...")
            self.on_status_change(False, "连接中...")
            
            self.socket = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            self.socket.settimeout(5)
            self.socket.connect((self.ip, self.port))
            
            self.is_connected = True
            self.on_status_change(True, "已连接")
            self.on_log("SUCCESS", "连接成功")
            
            # 发送握手
            self._send_handshake()
            
            # 进入接收循环
            buffer = b""
            self.socket.settimeout(2.0) # 循环读取超时
            
            while not self.stop_event.is_set():
                try:
                    data = self.socket.recv(4096)
                    if not data:
                        break # 连接关闭
                    
                    buffer += data
                    
                    # 解析包
                    while len(buffer) >= 16:
                        # 格式: sync(1) + version(1) + number(2) + length(4BE) + type(2) + reserved(6)
                        sync = buffer[0]
                        if sync != 0x5A:
                            # 寻找下一个同步头
                            next_sync = buffer.find(b'\x5A', 1)
                            if next_sync != -1:
                                buffer = buffer[next_sync:]
                            else:
                                buffer = b""
                            continue

                        length = struct.unpack('>I', buffer[4:8])[0]
                        total_length = 16 + length
                        
                        if len(buffer) < total_length:
                            break # 等待更多数据
                            
                        # 提取数据
                        payload = buffer[16:total_length]
                        buffer = buffer[total_length:]
                        
                        try:
                            # 解码 JSON
                            json_str = payload.decode('utf-8')
                            try:
                                data_obj = json.loads(json_str)
                                self.on_message(data_obj)
                            except json.JSONDecodeError:
                                # 尝试简单的非标准解析
                                if "{" in json_str: # 简单的容错
                                     self.on_log("WARN", f"非标准JSON: {json_str[:50]}...")
                        except Exception as e:
                            self.on_log("ERROR", f"数据解析失败: {e}")
                            
                except socket.timeout:
                    continue # 只是读取超时，检查 stop_event 后继续
                except Exception as e:
                    if not self.stop_event.is_set():
                        self.on_log("ERROR", f"接收错误: {e}")
                    break
        except Exception as e:
            self.on_log("ERROR", f"连接错误: {e}")
        finally:
            self.is_connected = False
            self.on_status_change(False, "连接断开")
            if self.socket:
                try:
                    self.socket.close()
                except:
                    pass

    def _send_handshake(self):
        try:
            # 协议 0x2455 (9301)
            sync = 0x5A
            version = 0x01
            number = 0x0001
            length = 0
            msg_type = 0x2455
            reserved = b'\x00' * 6
            
            header = struct.pack('<BBHIH6s', sync, version, number, length, msg_type, reserved)
            self.socket.sendall(header)
            self.on_log("INFO", "已发送握手请求")
        except Exception as e:
            self.on_log("ERROR", f"握手失败: {e}")

# ==========================================
# UI 界面 (Flet App)
# ==========================================

def main(page: ft.Page):
    page.title = "机器人端口测试工具 (Mobile)"
    page.theme_mode = ft.ThemeMode.SYSTEM
    page.scroll = ft.ScrollMode.ADAPTIVE
    page.padding = 10
    
    # 状态变量
    ip_value = "10.5.16.206"
    test_results = {p["port"]: "WAIT" for p in NetworkTools.PORTS_TO_TEST}
    is_looping = False
    loop_interval = 1.0
    
    # --- 组件引用 ---
    # 端口测试相关
    result_list = ft.Column(spacing=2)
    start_btn = ft.ElevatedButton("单次测试", icon=ft.icons.PLAY_ARROW)
    loop_switch = ft.Switch(label="循环测试 (1s)", value=False)
    status_text = ft.Text("准备就绪", size=12, color=ft.colors.GREY)
    
    # 推送相关
    push_status_icon = ft.Icon(ft.icons.CIRCLE, color=ft.colors.RED, size=15)
    push_status_text = ft.Text("未连接", color=ft.colors.RED)
    connect_btn = ft.ElevatedButton("连接监听", icon=ft.icons.LINK)
    simple_data_view = ft.Column(scroll=ft.ScrollMode.AUTO)
    raw_data_text = ft.Text("暂无数据", size=10, font_family="monospace", selectable=True)
    
    # --- 逻辑处理 ---
    
    def update_result_ui():
        # 重建结果列表
        result_list.controls.clear()
        
        # 统计
        success_count = 0
        fail_count = 0
        
        for item in NetworkTools.PORTS_TO_TEST:
            port = item["port"]
            status = test_results.get(port, "WAIT")
            
            # 颜色和图标
            if status == "OK":
                icon = ft.icons.CHECK_CIRCLE
                color = ft.colors.GREEN
                bg_color = ft.colors.GREEN_50
                success_count += 1
            elif status == "FAIL":
                icon = ft.icons.ERROR
                color = ft.colors.RED
                bg_color = ft.colors.RED_50
            else:
                icon = ft.icons.ACCESS_TIME_FILLED
                color = ft.colors.GREY
                bg_color = ft.colors.TRANSPARENT
            
            # 端口显示文本
            port_text = f"Port: {port}" if port != 0 else "PING"
            
            card = ft.Card(
                content=ft.Container(
                    content=ft.Row([
                        ft.Icon(icon, color=color),
                        ft.Column([
                            ft.Text(item["name"], weight=ft.FontWeight.BOLD),
                            ft.Text(f"{port_text} - {item['desc']}", size=12, color=ft.colors.GREY_700)
                        ], expand=True),
                        ft.Text("通畅" if status == "OK" else "阻塞" if status == "FAIL" else "待测", 
                               color=color, weight=ft.FontWeight.BOLD)
                    ], alignment=ft.MainAxisAlignment.SPACE_BETWEEN),
                    padding=10,
                    bgcolor=bg_color
                )
            )
            result_list.controls.append(card)
            
        status_text.value = f"测试完成: ✅ {success_count} / ❌ {fail_count}"
        page.update()

    def run_test_task(loop=False):
        nonlocal is_looping
        current_ip = ip_input.value
        
        status_text.value = "测试进行中..." 
        page.update()
        
        while True:
            # 并发测试
            with ThreadPoolExecutor(max_workers=8) as executor:
                future_map = {
                    executor.submit(NetworkTools.check_port, current_ip, item["port"]): item["port"]
                    for item in NetworkTools.PORTS_TO_TEST
                }
                
                for future in future_map:
                    port = future_map[future]
                    try:
                        is_ok = future.result()
                        test_results[port] = "OK" if is_ok else "FAIL"
                    except:
                        test_results[port] = "FAIL"
            
            update_result_ui()
            
            if not loop or not loop_switch.value:
                break
                
            time.sleep(loop_interval)
            
        start_btn.disabled = False
        status_text.value = "测试结束"
        page.update()

    def on_start_click(e):
        start_btn.disabled = True
        page.update()
        threading.Thread(target=run_test_task, args=(False,), daemon=True).start()

    def on_loop_change(e):
        if loop_switch.value:
            start_btn.disabled = True
            page.update()
            threading.Thread(target=run_test_task, args=(True,), daemon=True).start()
        # 如果关闭loop，循环线程会在下一次检查后自动退出

    # --- 推送逻辑 ---
    
    push_client = None
    
    def on_push_message(data):
        # 更新UI需注意线程安全
        # 提取关键信息
        info_lines = []
        
        # 辅助函数：安全获取嵌套值
        def get_val(d, *keys):
            curr = d
            for k in keys:
                if isinstance(curr, dict) and k in curr:
                    curr = curr[k]
                else:
                    return "--"
            return str(curr)

        # 构造简单视图数据
        info_lines.append(ft.Text(f"X: {get_val(data, 'x')} | Y: {get_val(data, 'y')} | Angle: {get_val(data, 'angle')}", weight=ft.FontWeight.BOLD))
        info_lines.append(ft.Text(f"电量: {get_val(data, 'battery_level')}% | 电压: {get_val(data, 'voltage')}V"))
        info_lines.append(ft.Text(f"站点: {get_val(data, 'current_station')} | 任务: {get_val(data, 'task_status')}"))
        info_lines.append(ft.Text(f"速度: {get_val(data, 'vx')} m/s | 阻挡: {get_val(data, 'blocked')}"))
        info_lines.append(ft.Divider())
        
        simple_data_view.controls = info_lines
        
        # 更新Raw视图 (只保留最后1000字符避免卡顿)
        json_str = json.dumps(data, indent=2, ensure_ascii=False)
        raw_data_text.value = json_str
        
        page.update()

    def on_push_status(connected, msg):
        push_status_icon.color = ft.colors.GREEN if connected else ft.colors.RED
        push_status_text.value = msg
        push_status_text.color = ft.colors.GREEN if connected else ft.colors.RED
        connect_btn.text = "停止监听" if connected else "连接监听"
        connect_btn.icon = ft.icons.STOP if connected else ft.icons.LINK
        connect_btn.style = ft.ButtonStyle(bgcolor=ft.colors.RED_100) if connected else None
        page.update()
    
    def on_push_log(level, msg):
        # 移动端暂不显示详细日志，避免刷屏
        print(f"[{level}] {msg}")

    def on_connect_click(e):
        nonlocal push_client
        if push_client and push_client.is_connected:
            push_client.disconnect()
        else:
            current_ip = ip_input.value
            push_client = PushClient(current_ip, 19301, on_push_message, on_push_status, on_push_log)
            push_client.connect()

    # --- UI 布局 ---

    ip_input = ft.TextField(label="机器人 IP 地址", value=ip_value, prefix_icon=ft.icons.COMPUTER)

    # Tab 1: 端口测试
    tab_tester = ft.Container(
        content=ft.Column([
            ft.Row([start_btn, loop_switch], alignment=ft.MainAxisAlignment.SPACE_BETWEEN),
            ft.Divider(),
            ft.Text("端口状态", weight=ft.FontWeight.BOLD),
            result_list,
            ft.Container(content=status_text, padding=5)
        ], scroll=ft.ScrollMode.AUTO),
        padding=10
    )

    # Tab 2: 数据监听
    tab_monitor = ft.Container(
        content=ft.Column([
            ft.Row([push_status_icon, push_status_text], alignment=ft.MainAxisAlignment.CENTER),
            connect_btn,
            ft.Divider(),
            ft.Tabs(
                selected_index=0,
                animation_duration=300,
                tabs=[
                    ft.Tab(
                        text="关键数据",
                        content=ft.Container(content=simple_data_view, padding=10)
                    ),
                    ft.Tab(
                        text="原始 JSON",
                        content=ft.Container(
                            content=ft.Column([raw_data_text], scroll=ft.ScrollMode.AUTO),
                            padding=10
                        )
                    ),
                ],
                expand=True
            )
        ], expand=True),
        padding=10
    )

    t = ft.Tabs(
        selected_index=0,
        animation_duration=300,
        tabs=[
            ft.Tab(text="端口测试", icon=ft.icons.SPEED, content=tab_tester),
            ft.Tab(text="数据监听", icon=ft.icons.DATA_OBJECT, content=tab_monitor),
        ],
        expand=True,
    )

    page.add(ip_input, t)
    
    # 初始化一次UI
    update_result_ui()

if __name__ == "__main__":
    ft.app(target=main)
