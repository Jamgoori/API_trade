# 코인 봇(pumpfade 실거래)을 공모아 Lightsail 서버로 옮기기

공모아 웹을 올린 서버(exam-aggregator 저장소 `deploy/README.md`: **Lightsail 서울 · Ubuntu 24.04 · 4GB**)에
pumpfade 실거래 봇을 같이 올려요. PC(윈도우)에서 돌리던 봇을 그대로 옮기는 순서예요. 처음 시작하는 거면 3단계까지 한 뒤
`pumpfade/README.md`의 [실거래](../pumpfade/README.md#실거래-live) 순서를 따르세요.

```
Lightsail 서버 (서울, 고정 IP)
 ├─ 공모아 웹      Docker (web · cloudflared · cron)   ~/gongmoa
 └─ 코인 봇        systemd pumpfade-live.service       ~/API_trade   ─▶ 바이낸스 선물 API
```

같은 서버에 둬도 되는 이유:

- **서울 리전은 바이낸스가 막지 않아요.** 미국 리전은 막혀요(HTTP 451).
- 봇은 **들어오는 연결을 받지 않아요.** Lightsail 방화벽은 지금처럼 SSH(22)만 열어 두면 돼요.
- 봇 서비스에는 **메모리 상한 1GB**가 걸려 있어서, 봇에 문제가 생겨도 공모아는 영향을 받지 않아요. 또 웹 빌드로 CPU가 바쁠 때도
  **CPU를 먼저 받아서** 09:00·10:00 주문이 밀리지 않아요(`deploy/pumpfade-live.service`).
- 바이낸스 키는 **선물 거래만** 켜고 **출금은 끄고** **IP 제한**을 걸어요. 그래서 서버가 뚫려도 돈을 빼 갈 수는 없어요.

| 단계 | 어디서 | 할 일 | PC 봇 |
|---|---|---|---|
| 1 | Lightsail | 고정 IP 붙이기 | 계속 돎 |
| 2 | 바이낸스 | API 키 IP 제한에 서버 IP 추가 | 계속 돎 |
| 3 | 서버 | 저장소 받기 + 설치 | 계속 돎 |
| 4 | PC → 서버 | `.env`(키) 복사 + 서버에서 점검 | 계속 돎 |
| 5 | PC → 서버 | **전환**: PC 봇 끄기 → 기록(DB) 복사 → 서버 봇 켜기 | 끔 |
| 6 | 며칠 뒤 | 바이낸스 IP 제한에서 집 IP 지우기 | 지움 |

---

## 1. 고정 IP 붙이기 (Lightsail)

바이낸스 IP 제한에는 바뀌지 않는 IP가 필요해요. Lightsail 서버의 기본 공인 IP는 서버를 멈췄다 켜면 바뀌어요.

1. Lightsail → **네트워킹(Networking)** 탭 → **고정 IP 생성(Create static IP)**
2. 리전 **서울**, 연결할 인스턴스 **`gongmoa-web`**, 이름 `gongmoa-ip` → 생성
3. 화면에 보이는 고정 IP(예: `3.35.x.x`)를 적어 두세요.

- 인스턴스에 붙어 있는 동안은 **무료**예요. 붙이지 않고 놔두면 요금이 나와요.
- 붙이는 순간 서버의 공인 IP가 바뀌어요. 공모아 사이트는 Cloudflare 터널(서버에서 바깥으로 나가는 연결)로 들어오기 때문에
  영향이 없어요. 열려 있던 브라우저 SSH 창만 다시 열면 돼요.
- 고정 IP를 **삭제(release)하지 마세요.** 같은 주소를 다시 받을 수 없어서 바이낸스 IP 제한을 새로 고쳐야 해요.

## 2. 바이낸스 API 키에 서버 IP 추가

바이낸스 → **API 관리** → 지금 봇이 쓰는 키 → **편집** → "신뢰할 수 있는 IP만 접근 허용"에 1단계 고정 IP를 **추가**하고 저장해요.

- 새 키를 만들 필요는 없어요. 같은 키를 PC와 서버에서 같이 쓸 수 있어요.
- **집(PC) IP는 아직 지우지 마세요.** 전환이 끝날 때까지 PC 봇이 써야 해요(6단계에서 지워요).
- 권한은 지금 그대로 둬요. **읽기 + 선물 거래**만 켜고 **출금 · 유니버설 전송**은 끈 상태예요.

## 3. 서버에 설치

Lightsail 인스턴스 화면에서 **"SSH를 사용하여 연결"**(브라우저 터미널)을 열고:

```bash
git clone https://github.com/Jamgoori/API_trade.git ~/API_trade
cd ~/API_trade
bash deploy/install_pumpfade.sh live
```

API_trade는 공개 저장소라 공모아처럼 Deploy key를 만들 필요가 없어요. 설치 스크립트는 다음 일을 해요.

- 파이썬 가상환경 준비: 우분투 24.04에 없는 `python3.12-venv`는 자동으로 설치해요.
- `.env`와 `data/` 만들기: 본인만 읽을 수 있게 만들어요.
- `pumpfade-live` 서비스 등록: 부팅하면 자동으로 켜지지만, 지금 바로 시작하지는 않아요.

끝에 이 두 줄이 나와야 해요.

```
바이낸스 선물 API 연결: OK
이 서버의 공인 IP: 3.35.x.x  → ...
```

- 공인 IP는 **1단계 고정 IP와 같아야** 해요. 다르면 고정 IP가 이 인스턴스에 붙었는지 확인하세요.
- `!! 바이낸스가 이 서버의 지역을 막고 있어요 (HTTP 451)`가 나오면 서울 리전 서버가 아니라는 뜻이에요.

## 4. 키 옮기고 서버에서 점검 (PC 봇은 계속 켜 둠)

**4-1. Lightsail SSH 키 받기 (PC)**

Lightsail → 오른쪽 위 계정 메뉴 → **계정(Account)** → **SSH 키** → **기본 키(Default keys)** → **서울(ap-northeast-2)** 줄의 다운로드를 눌러요.
`LightsailDefaultKey-ap-northeast-2.pem` 파일이 다운로드 폴더에 생겨요. 이 파일이 있으면 서버에 들어갈 수 있으니 남에게 주지 마세요.

**4-2. `.env` 복사 (PC, PowerShell)**

`고정IP` 자리에 1단계 주소를 넣어요.

```powershell
cd $HOME\API_trade
$key = "$HOME\Downloads\LightsailDefaultKey-ap-northeast-2.pem"
$server = "ubuntu@고정IP"
scp -i $key .env "${server}:API_trade/.env"
```

- 처음 접속하면 `Are you sure you want to continue connecting` 질문이 나와요. `yes`를 입력하세요.
- `bad permissions`나 `UNPROTECTED PRIVATE KEY FILE`이 나오면 아래 명령을 실행한 뒤 다시 하세요.
  ```powershell
  icacls $key /inheritance:r /grant:r "$($env:USERNAME):R"
  ```
- 키는 SSH로 암호화돼서 옮겨져요. 채팅이나 메모장 동기화 같은 다른 곳에는 붙여넣지 마세요.

**4-3. 서버에서 점검**

```bash
cd ~/API_trade
chmod 600 .env
.venv-pumpfade/bin/python -m pumpfade selftest --mainnet
```

- BTCUSDT에 체결되지 않을 먼 가격으로 주문을 넣었다가 바로 취소해요. BTC는 봇이 거래하는 코인(거래대금 100위 밖)이 아니라서 PC 봇과 겹치지 않아요.
- `ALL OK`가 나오고 `OK   key is IP-restricted`가 보이면 통과예요.
- `-2015`(Invalid API-key, IP, or permissions)가 나오면 2단계에서 넣은 IP가 이 서버의 IP와 다른 거예요.

## 5. 전환: PC 봇 끄기 → 기록 옮기기 → 서버 봇 켜기

**시간:** 한국 시간 **08:50~10:10은 피하세요**(09:00 진입, 10:00 남은 물량 처리). 그 밖에는 언제든 괜찮아요.
텔레그램 `/scan`에 `상장빔 예정`이 10분 안으로 잡혀 있으면 그 시간이 지나고 하세요. 전환은 5분이면 끝나요.

들고 있는 포지션은 그대로 둬도 돼요. 거래소에 걸린 손절·익절 주문은 봇이 꺼져 있어도 작동하고, 기록(DB)을 옮기면
서버 봇이 48시간 정리와 손절 관리를 이어서 해요. **기록을 옮기지 않으면** 서버 봇이 지금 포지션을 "모르는 포지션"으로 보고 손대지 않아요.
손절해서 제외한 코인 목록과 자산 고점도 함께 사라지니 꼭 옮기세요.

**5-1. PC 봇 끄기 (PC, 관리자 PowerShell)**

시작 버튼 → PowerShell **마우스 오른쪽 → 관리자 권한으로 실행**:

```powershell
cd $HOME\API_trade
powershell -ExecutionPolicy Bypass -File deploy\windows\install_autostart.ps1 -Remove
python -m pumpfade status --live
```

- `-Remove`는 봇을 멈추고 윈도우 자동 시작도 지워요. 그래서 PC를 재부팅해도 다시 켜지지 않아요.
- 자동 시작 대신 창을 띄워 직접 돌리고 있었다면 그 창에서 Ctrl+C를 누르세요.
- 마지막 줄 `status --live`의 출력(포지션 목록)은 서버에서 비교할 거라 그대로 두세요.

> **두 곳에서 동시에 켜면 안 돼요.** 한 대에서는 잠금 파일이 막아 주지만, PC와 서버는 서로를 몰라서 같은 신호에 주문이 두 번 나가요.
> 텔레그램 명령 받기도 서로 충돌해요.

**5-2. 기록(DB) 복사 (같은 PowerShell 창)**

```powershell
$key = "$HOME\Downloads\LightsailDefaultKey-ap-northeast-2.pem"
$server = "ubuntu@고정IP"
scp -i $key data\pumpfade-live.sqlite "${server}:API_trade/data/pumpfade-live.sqlite"
```

**5-3. 서버 봇 켜기 (서버)**

```bash
cd ~/API_trade
chmod 600 data/pumpfade-live.sqlite
.venv-pumpfade/bin/python -m pumpfade status --live    # 5-1 에서 PC 가 보여 준 목록과 같아야 해요
sudo systemctl start pumpfade-live
journalctl -u pumpfade-live -f                         # Ctrl+C 로 나와도 봇은 계속 돌아요
```

**5-4. 확인**

- [ ] 텔레그램 `/status`에 서버 봇이 답한다(포지션이 PC 때와 같다)
- [ ] 로그에 오류가 반복되지 않는다: `journalctl -u pumpfade-live -n 50 --no-pager`
- [ ] 다음 날 09:01 스캔 알림과 09:35 요약이 온다
- [ ] healthchecks를 쓰고 있다면 신호가 계속 들어온다(같은 `PUMPFADE_HEARTBEAT_URL`)

페이퍼 봇(`pumpfade paper`)도 PC에서 돌리고 있었다면, 같은 방법으로 `data\pumpfade.sqlite`를 옮겨요.
그다음 서버에서 `bash deploy/install_pumpfade.sh`(뒤에 `live` 없이) → `sudo systemctl start pumpfade`를 실행하세요.

## 6. 며칠 뒤 정리

- 바이낸스 API 키의 IP 제한에서 **집 IP를 지워요.** 이제 키는 서버에서만 통해요.
- PC의 `.env`에서 `BINANCE_API_KEY` / `BINANCE_API_SECRET` 값을 지워요.

---

## 운영

| 할 일 | 명령 (서버, `cd ~/API_trade`) |
|---|---|
| 포지션 | `.venv-pumpfade/bin/python -m pumpfade status --live` (텔레그램 `/status`) |
| 성과 | `.venv-pumpfade/bin/python -m pumpfade report --live` (텔레그램 `/report`) |
| 로그 | `journalctl -u pumpfade-live -n 100 --no-pager` |
| 멈추기 / 켜기 / 재시작 | `sudo systemctl stop / start / restart pumpfade-live` |
| 메모리 | `systemctl status pumpfade-live` 의 `Memory:` 줄 (상한 1GB) |
| 코드 업데이트 | `git pull && bash deploy/install_pumpfade.sh live && sudo systemctl restart pumpfade-live` (08:50~10:10 말고) |
| 비상 전체 정리 | `sudo systemctl stop pumpfade-live && .venv-pumpfade/bin/python -m pumpfade flatten --i-understand-live` |

`.env`를 고친 뒤(예: `PUMPFADE_LIVE_MARGIN_FRACTION=0.12`)에는 `sudo systemctl restart pumpfade-live`를 실행하세요.

**공모아 서버와 같이 쓰면서 알아 둘 것**

- **새벽 4:30 자동 재부팅**: 공모아 `setup-server.sh`는 보안 업데이트에 재부팅이 필요할 때만 새벽 4:30에 서버를 재부팅해요.
  봇은 부팅하면 저절로 켜지고, DB를 읽어 이어서 돌아요. 재부팅하는 1~2분 동안에도 거래소 손절·익절은 그대로 작동해요.
- **공모아 자동 배포**(`deploy.sh`)는 `~/gongmoa` 폴더와 Docker 이미지만 건드려요. `~/API_trade`는 건드리지 않아요.
- 서버 시간대는 Asia/Seoul이지만, 봇은 시간대 설정과 상관없이 UTC 일봉 기준(= 09:00 KST)으로 돌아요.
- **서버를 바꿀 때**(공모아 README "메모리"처럼 스냅샷으로 8GB 서버를 만들 때)는 이 순서를 지키세요. 두 서버에서 봇이 같이 켜지면 안 돼요.
  1. 옛 서버에서 `sudo systemctl disable --now pumpfade-live`를 실행해요. 봇을 멈추고 자동 시작도 꺼요.
  2. 스냅샷을 떠요. 봇을 멈춘 뒤에 떠야 기록이 최신이고, 새 서버도 봇이 꺼진 채로 부팅돼요.
  3. 스냅샷으로 새 서버를 만들어요.
  4. 네트워킹 탭에서 고정 IP를 옛 서버에서 **분리**하고 새 서버에 **연결**해요.
  5. 새 서버에서 `sudo systemctl enable --now pumpfade-live`를 실행해요.
  6. 확인이 끝나면 옛 서버를 지워요.
