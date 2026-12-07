#!/usr/bin/env bash
# pumpfade 설치 (Ubuntu/Debian VPS). 저장소 폴더 안에서 실행:
#   bash deploy/install_pumpfade.sh        → 페이퍼 봇 서비스 (pumpfade.service)
#   bash deploy/install_pumpfade.sh live   → 실거래 봇 서비스 (pumpfade-live.service)
# - 가벼운 전용 가상환경(.venv-pumpfade)에 requests, python-dotenv 만 설치
# - systemd 서비스 pumpfade.service 등록 (부팅 시 자동 시작, 죽으면 30초 뒤 재시작). 시작은 직접 합니다.
set -euo pipefail

cd "$(dirname "$0")/.."
REPO="$(pwd)"
RUN_USER="${SUDO_USER:-$(id -un)}"
NAME=pumpfade
[ "${1:-}" = "live" ] && NAME=pumpfade-live
PY="${PYTHON:-python3}"
if ! "$PY" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 11) else 1)'; then
  echo "Python 3.11 이상이 필요합니다: sudo apt install -y python3.12 python3.12-venv 후 PYTHON=python3.12 bash deploy/install_pumpfade.sh"
  exit 1
fi
SUDO=""
[ "$(id -u)" -ne 0 ] && SUDO="sudo"
# 우분투는 가상환경을 만드는 부분(ensurepip)이 python3.X-venv 패키지로 따로 있어요. 없으면 설치합니다
if ! "$PY" -c 'import ensurepip' 2>/dev/null; then
  VENV_PKG="$("$PY" -c 'import sys; print(f"python{sys.version_info[0]}.{sys.version_info[1]}-venv")')"
  if ! command -v apt-get >/dev/null; then
    echo "$VENV_PKG 패키지(ensurepip)를 먼저 설치하세요"
    exit 1
  fi
  echo "$VENV_PKG 설치 중 (가상환경을 만들 때 필요)"
  $SUDO apt-get update -q >/dev/null
  $SUDO apt-get install -y -q "$VENV_PKG" >/dev/null
fi
# 만들다 실패한 가상환경(pip 없음)은 지우고 다시 만듭니다
[ -x .venv-pumpfade/bin/pip ] || { rm -rf .venv-pumpfade; "$PY" -m venv .venv-pumpfade; }
.venv-pumpfade/bin/pip install --upgrade pip >/dev/null
.venv-pumpfade/bin/pip install "requests>=2.31" "python-dotenv>=1.0" >/dev/null
mkdir -p data
chmod 700 data
[ -f .env ] || { cp .env.example .env; echo ".env 생성: 텔레그램 알림을 원하면 TELEGRAM_BOT_TOKEN / TELEGRAM_CHAT_ID 를 채우세요"; }
chmod 600 .env
if [ "$(id -u)" -eq 0 ] && [ "$RUN_USER" != "root" ]; then
  chown -R "$RUN_USER": .venv-pumpfade data .env
fi

UNIT=/etc/systemd/system/$NAME.service
TMP="$(mktemp)"
sed -e "s|@REPO@|$REPO|g" -e "s|@USER@|$RUN_USER|g" "deploy/$NAME.service" > "$TMP"
if [ -d /run/systemd/system ]; then
  $SUDO install -m 644 "$TMP" "$UNIT"
  $SUDO systemctl daemon-reload
  $SUDO systemctl enable "$NAME" >/dev/null
  echo "systemd 서비스 등록: $UNIT (아직 시작하지 않았습니다)"
else
  echo "systemd 가 없어 서비스 등록을 건너뜁니다. pumpfade/README.md 의 직접 실행 방법을 따르세요"
fi
rm -f "$TMP"

if [ "$NAME" = "pumpfade-live" ]; then
# 이 서버에서 바이낸스 선물 API 가 열리는지(미국처럼 막힌 지역이면 451), 바이낸스가 보는 이 서버의 IP 는 무엇인지
if command -v curl >/dev/null; then
  echo
  code="$(curl -s -o /dev/null -m 10 -w '%{http_code}' https://fapi.binance.com/fapi/v1/ping || true)"
  case "$code" in
    200) echo "바이낸스 선물 API 연결: OK" ;;
    451|403) echo "!! 바이낸스가 이 서버의 지역을 막고 있어요 (HTTP $code). 미국 리전이면 서울·도쿄·싱가포르에 서버를 새로 만드세요" ;;
    *) echo "!! 바이낸스 선물 API 에 연결하지 못했어요 (HTTP ${code:-없음}). 네트워크를 확인하세요" ;;
  esac
  ip="$(curl -s -4 -m 10 https://checkip.amazonaws.com | tr -d '[:space:]' || true)"
  [ -n "$ip" ] && echo "이 서버의 공인 IP: $ip  → 바이낸스 API 키의 IP 제한에 이 주소를 넣으세요" \
    "(AWS 는 고정 IP 를 붙인 뒤의 주소여야 해요: Lightsail '고정 IP', EC2 'Elastic IP')"
fi
cat <<MSG

실거래 서비스를 등록했어요 (아직 시작하지 않았습니다). PC 에서 돌리던 봇을 옮기는 거면 deploy/LIGHTSAIL.md,
처음 시작하는 거면 pumpfade/README.md 의 '실거래' 순서대로:
  1) .env 에 BINANCE_TESTNET_API_KEY / SECRET 을 넣고  .venv-pumpfade/bin/python -m pumpfade selftest
  2) .env 에 BINANCE_API_KEY / SECRET 을 넣고          .venv-pumpfade/bin/python -m pumpfade selftest --mainnet
  3) sudo systemctl start pumpfade-live
  4) journalctl -u pumpfade-live -f
  5) .venv-pumpfade/bin/python -m pumpfade status --live
  긴급 정리: sudo systemctl stop pumpfade-live 후  .venv-pumpfade/bin/python -m pumpfade flatten --i-understand-live
MSG
exit 0
fi

cat <<MSG

다음 순서로 진행하세요 (pumpfade/README.md 참고):
  1) .venv-pumpfade/bin/python -m pumpfade scan        # 어제 신호 확인 (주문 없음)
  2) sudo systemctl start pumpfade                     # 페이퍼 봇 시작
  3) journalctl -u pumpfade -f                         # 로그 보기
  4) .venv-pumpfade/bin/python -m pumpfade report      # 성과 보기
MSG
