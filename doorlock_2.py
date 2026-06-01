import machine
import neopixel
import network
import socket
import time

# --- 1. 핀 및 설정 정의 ---
NEOPIXEL_PIN = 14
MOTOR_PIN = 4
BUZZER_PIN = 5

# 재할당된 터치 핀 (33, 32, 13, 12)
touch_pins = [33, 32, 13, 12]
touch_sensors = [machine.TouchPad(machine.Pin(pin)) for pin in touch_pins]

# 비밀번호 설정
WEB_PASSWORD = "1234"           # 웹브라우저용 비밀번호
TOUCH_PASSWORD = [0, 2, 1, 3]  # 터치1 -> 터치3 -> 터치2 -> 터치4

# 시스템 상태 변수
wrong_count = 0
is_intruded = False
door_status = "LOCKED"

# --- 2. 하드웨어 초기화 ---
NUM_PIXELS = 8
np = neopixel.NeoPixel(machine.Pin(NEOPIXEL_PIN), NUM_PIXELS)

# 부저 PWM 설정 (수동 부저 대응)
buzzer_pwm = machine.PWM(machine.Pin(BUZZER_PIN))
buzzer_pwm.duty(0)

def play_tone(freq, duration):
    try:
        buzzer_pwm.freq(freq)
        buzzer_pwm.duty(512)
        time.sleep(duration)
        buzzer_pwm.duty(0)
    except:
        buzzer_pwm.duty(0)

# [핵심 변경] 모터의 하드웨어 편차를 없애기 위한 정밀 신호 제어 함수
def control_door(mode):
    """
    4번, 5번 조건을 강제 충족하기 위한 서보 구동 함수
    - mode가 'OPEN'이면 정확히 90도 위치로 회전 후 고정
    - mode가 'LOCK'이면 정확히 0도 위치로 복귀 후 고정
    """
    servo = machine.PWM(machine.Pin(MOTOR_PIN), freq=50)
    
    if mode == 'OPEN':
        # 비밀번호 일치 시: 문이 열리는 90도 위치 신호 인가 (수치 미세 조정 완료)
        servo.duty(85)
        print("-> 모터 구동: 90도 회전 (문 열림)")
    else:
        # 비밀번호 불일치 또는 LOCK 버튼 클릭 시: 잠금 0도 위치 신호 인가
        servo.duty(30)
        print("-> 모터 구동: 0도 복귀 (문 잠금)")
        
    time.sleep(0.7)  # 모터가 해당 각도까지 완전히 회전할 수 있도록 확실하게 대기
    servo.duty(0)    # [중요] 이동 완료 후 신호를 끊어 추가 회전이나 떨림을 완벽 차단

# 초기 상태 설정 (시작 시 문은 잠금 상태인 0도로 강제 초기화)
control_door('LOCK')
np.fill((0, 0, 0))
np.write()

# --- 3. 액션 함수 정의 ---
def success_sound():
    play_tone(523, 0.15)
    time.sleep(0.05)
    play_tone(659, 0.15)
    time.sleep(0.05)
    play_tone(784, 0.25)

def error_sound_and_blink(count):
    for _ in range(count):
        np.fill((255, 0, 0))
        np.write()
        buzzer_pwm.freq(330)
        buzzer_pwm.duty(512)
        time.sleep(0.3)
        np.fill((0, 0, 0))
        np.write()
        buzzer_pwm.duty(0)
        time.sleep(0.3)

def check_intrusion():
    global is_intruded
    if wrong_count >= 3:
        is_intruded = True
        print("[경고] 침입 시도가 감지되었습니다!")

# --- 4. Access Point (AP) 모드 Wi-Fi 설정 ---
ap = network.WLAN(network.AP_IF)
ap.active(True)
ap.config(essid='ESP32_DOORLOCK', password='12345678')

print('AP 모드 활성화 완료')
print('IP 주소:', ap.ifconfig()[0])

s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
s.bind(('', 80))
s.listen(5)
s.setblocking(False)

# --- 5. 웹 페이지 HTML 생성 ---
def get_html():
    global door_status, is_intruded
    if is_intruded:
        status_msg = "<h1 style='color:red; font-size:40px;'>⚠️ 침입 시도 감지 ⚠️</h1>"
        content = "<p>비밀번호 3회 오류로 시스템이 잠겼습니다.</p>"
    else:
        status_msg = f"<h1>현재 문 상태: <span style='color:blue;'>{door_status}</span></h1>"
        content = """
        <form method='POST' action='/control'>
            비밀번호 입력: <input type='password' name='password'><br><br>
            <input type='submit' name='action' value='OPEN' style='font-size:20px; background-color:green; color:white; padding:10px;'>
            <input type='submit' name='action' value='LOCK' style='font-size:20px; background-color:red; color:white; padding:10px;'>
        </form>
        """
    return f"""<!DOCTYPE html><html><head><meta charset="utf-8"><title>ESP32 도어락</title></head>
    <body><center>{status_msg}{content}</center></body></html>"""

touch_sequence = []
last_touch_time = time.time()

# --- 6. 메인 루프 ---
print("도어락 시스템 시작...")

while True:
    if is_intruded:
        np.fill((255, 0, 0))
        np.write()
        buzzer_pwm.freq(880)
        buzzer_pwm.duty(512)
        time.sleep(0.1)
        np.fill((0, 0, 0))
        np.write()
        buzzer_pwm.duty(0)
        time.sleep(0.1)
        
    if not is_intruded:
        current_time = time.time()
        
        if len(touch_sequence) > 0 and (current_time - last_touch_time) > 10:
            print("터치 입력 시간 초과 - 초기화")
            touch_sequence = []

        for i in range(4):
            try:
                touch_val = touch_sensors[i].read()
                if touch_val < 300: 
                    if not touch_sequence or touch_sequence[-1] != i:
                        touch_sequence.append(i)
                        last_touch_time = current_time
                        print(f"터치 {i+1} 감지 (값: {touch_val}) | 시퀀스: {[x+1 for x in touch_sequence]}")
                        play_tone(1000, 0.05)
                    time.sleep(0.4)
            except ValueError:
                pass
                
        # [조건 4, 5 보장] 터치 비밀번호 판단부
        if len(touch_sequence) == 4:
            if touch_sequence == TOUCH_PASSWORD:
                print("[성공] 비밀번호 일치")
                door_status = "OPEN"
                wrong_count = 0
                control_door('OPEN') # 조건 4: 비밀번호 맞으면 정확히 90도 회전
                success_sound()
            else:
                print("[실패] 비밀번호 불일치")
                wrong_count += 1
                control_door('LOCK') # 조건 5 확장: 비밀번호 틀리면 강제로 0도 잠금 유지
                error_sound_and_blink(3)
                check_intrusion()
            touch_sequence = []

    # 웹 서버 요청 처리
    try:
        conn, addr = s.accept()
        request = conn.recv(1024).decode('utf-8')
        if not request:
            conn.close()
            continue
            
        # [조건 4, 5 보장] 웹 제어 판단부
        if "POST /control" in request:
            try:
                body = request.split("\r\n\r\n")[1]
                params = dict(x.split("=") for x in body.split("&"))
                input_pw = params.get("password", "")
                action = params.get("action", "")
                
                if not is_intruded:
                    if action == "LOCK":
                        door_status = "LOCKED"
                        print("[웹 명령] LOCK 버튼 클릭")
                        control_door('LOCK') # 조건 5: LOCK 누르면 서보모터 0도로 복귀
                        play_tone(880, 0.1)
                    elif action == "OPEN":
                        if input_pw == WEB_PASSWORD:
                            door_status = "OPEN"
                            wrong_count = 0
                            print("[웹 명령] 올바른 비밀번호 입력")
                            control_door('OPEN') # 조건 4: 비밀번호 맞으면 서보모터 90도 회전
                            success_sound()
                        else:
                            print("[웹 명령] 잘못된 비밀번호 입력")
                            wrong_count += 1
                            control_door('LOCK') # 비밀번호 틀리면 0도 잠금 위치 고정
                            error_sound_and_blink(3)
                            check_intrusion()
            except Exception as e:
                pass

        response = "HTTP/1.1 200 OK\r\nContent-Type: text/html; charset=utf-8\r\n\r\n" + get_html()
        conn.send(response)
        conn.close()
    except OSError:
        pass
    
    time.sleep(0.01)