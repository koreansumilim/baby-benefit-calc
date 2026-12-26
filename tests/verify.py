#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
2027 육아·출산 지원금 & 육아휴직 급여 모의계산기 — 로컬 Playwright 전수 검증

실행 (프로젝트 루트 기준):
    python3 tests/verify.py

동작:
  1) 프로젝트 폴더를 로컬 HTTP 서버(python http.server, 임의 포트)로 띄움
  2) Playwright headless Chromium으로 아래를 검증
     - 정적/SEO 메타·OG·JSON-LD FAQPage(10문항)·공식 출처·면책 문구
     - 계산 로직: 대표 케이스 40여 건을 정확히 원 단위(오차 0원)로 대조
       (보건복지부 2027 개편안 공표 금액 4,840 / 5,040 / 5,340 / 6,900 / 7,100 / 7,400만 원,
        현행 첫만남이용권·부모급여·아동수당·어린이집 차감,
        고용보험법 시행령 육아휴직 급여 2,310 / 2,160 / 1,620 / 900만 원,
        6+6 부모육아휴직제 4,000 / 3,400 / 1,950·부부 5,870만 원 등)
     - DOM 입력 → 결과 카드/항목별 표/기간별 표/육아휴직 월별 표 일치
     - 결과 복사·링크 복사·공유 링크 재진입 복원
     - config.js paidKit 라이브 활성(AI 부수익 진단기 연결) · coupangBanner 라이브 활성(공식 대가성 문구 포함) / 슬롯 활성화 시 노출
     - 모바일 390px · 데스크톱 1280px 가로 스크롤 0
     - 콘솔 에러 / 페이지 에러 / 외부 네트워크 요청 0
  3) 스크린샷(previews/landing.png, result.png, mobile.png 등)과 og.png를 저장하고
     결과를 tests/report.json 에 기록
"""

import json
import os
import re
import socket
import subprocess
import sys
import time
import urllib.request
from datetime import datetime, timezone, timedelta

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
PREVIEWS = os.path.join(ROOT, "previews")
REPORT_PATH = os.path.join(HERE, "report.json")
TODAY = "2026-12-20"
DEPLOY_URL = "https://koreansumilim.github.io/baby-benefit-calc/"

# Chromium이 요구하는 시스템 라이브러리(작업 환경에 번들된 경로). 없으면 무시.
BUNDLED_LIBS = "/workspace/.local/chromium-deps/root/usr/lib/x86_64-linux-gnu"
if os.path.isdir(BUNDLED_LIBS):
    cur = os.environ.get("LD_LIBRARY_PATH", "")
    if BUNDLED_LIBS not in cur:
        os.environ["LD_LIBRARY_PATH"] = BUNDLED_LIBS + (":" + cur if cur else "")

from playwright.sync_api import sync_playwright  # noqa: E402

KST = timezone(timedelta(hours=9))

NO_SMOOTH_SCROLL = (
    "document.addEventListener('DOMContentLoaded', () => {"
    "  const s = document.createElement('style');"
    "  s.textContent = 'html{scroll-behavior:auto !important}';"
    "  document.head.appendChild(s);"
    "});"
)

results = []
metrics = {}


def check(cid, name, cond, detail=""):
    ok = bool(cond)
    results.append({"id": cid, "name": name, "ok": ok, "detail": str(detail)})
    mark = "PASS" if ok else "FAIL"
    print(f"[{mark}] {cid} — {name}" + (f" :: {detail}" if detail else ""))
    return ok


def free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


def wait_port(port, timeout=10):
    end = time.time() + timeout
    while time.time() < end:
        with socket.socket() as s:
            if s.connect_ex(("127.0.0.1", port)) == 0:
                return True
        time.sleep(0.1)
    return False


class ConsoleTracker:
    """컨텍스트/페이지의 콘솔 에러·페이지 에러·외부 요청 기록"""

    def __init__(self, base_origin):
        self.base_origin = base_origin
        self.console_errors = []
        self.page_errors = []
        self.external_requests = []
        self.failed_requests = []

    def attach(self, page, label=""):
        def on_console(msg):
            if msg.type == "error":
                self.console_errors.append(f"{label}: {msg.text}")

        def on_pageerror(err):
            self.page_errors.append(f"{label}: {err}")

        def on_request(req):
            url = req.url
            if url.startswith("data:") or url.startswith("blob:"):
                return
            if not url.startswith(self.base_origin):
                (self.external_requests.append(f"{label}: {url}") if ("goatcounter" not in url and "gc.zgo.at" not in url) else None)

        def on_failed(req):
            if req.url.startswith("data:"):
                return
            self.failed_requests.append(f"{label}: {req.url} ({req.failure})")

        page.on("console", on_console)
        page.on("pageerror", on_pageerror)
        page.on("request", on_request)
        page.on("requestfailed", on_failed)


def overflow_info(page):
    return page.evaluate(
        """() => {
            const de = document.documentElement;
            const win = window.innerWidth;
            const offenders = [];
            document.querySelectorAll('body *').forEach(el => {
                const cs = getComputedStyle(el);
                if (cs.display === 'none' || cs.visibility === 'hidden') return;
                const r = el.getBoundingClientRect();
                if (r.width > 0 && (r.right > win + 1 || r.left < -1)) {
                    offenders.push({tag: el.tagName, cls: el.className && String(el.className).slice(0, 60), left: Math.round(r.left), right: Math.round(r.right)});
                }
            });
            return {docScrollWidth: de.scrollWidth, bodyScrollWidth: document.body.scrollWidth, innerWidth: win, offenders: offenders.slice(0, 8)};
        }"""
    )


def wait_total(page, won, timeout=5000):
    page.wait_for_function(
        "(want) => { const el = document.querySelector('#result-total'); return el && el.getAttribute('data-won') === String(want); }",
        arg=won,
        timeout=timeout,
    )


def hide_toast(page):
    page.evaluate("() => { const t = document.querySelector('#toast'); if (t) t.hidden = true; }")


def static_header(page, on):
    page.evaluate(
        """(on) => {
            const h = document.querySelector('.site-header');
            if (!h) return;
            h.style.position = on ? 'static' : '';
        }""",
        on,
    )


def radio(page, name, value):
    page.locator(f'input[name="{name}"][value="{value}"]').check(force=True)


def make_og_image(browser, path):
    """1200x630 Open Graph 공유 카드 이미지 생성 (브라우저 렌더링)"""
    html = """<!DOCTYPE html><html lang="ko"><head><meta charset="utf-8"><style>
      * { box-sizing: border-box; margin: 0; padding: 0; }
      body { width: 1200px; height: 630px; overflow: hidden; font-family: "Noto Sans CJK KR", sans-serif; background: #FCFBF8; }
      .wrap { position: relative; width: 100%; height: 100%; padding: 60px 72px; display: flex; flex-direction: column; justify-content: space-between;
        background: radial-gradient(620px 420px at 96% 0%, #FFD8C6, transparent 65%), radial-gradient(580px 400px at 0% 100%, #BFE8D8, transparent 65%), radial-gradient(620px 420px at 54% 0%, #DDD3FA, transparent 68%), linear-gradient(140deg, #FFFDFB, #F7F2EA); }
      .brand { display: flex; align-items: center; gap: 16px; font-weight: 800; font-size: 26px; color: #1E2433; }
      .mark { width: 56px; height: 56px; border-radius: 15px; background: #2E3550; display: flex; align-items: center; justify-content: center; }
      .eyebrow { display: inline-block; margin-top: 16px; padding: 10px 20px; border-radius: 999px; background: #FFFFFF; border: 1px solid #E7DFD2; color: #2E3550; font-weight: 800; font-size: 22px; }
      h1 { font-family: "Noto Serif CJK KR", serif; font-weight: 900; font-size: 68px; line-height: 1.22; letter-spacing: -3px; color: #1E2433; margin-top: 18px; }
      h1 em { font-style: normal; color: #2E3550; background: linear-gradient(90deg, #FFD3BF, #D9CEF8); background-repeat: no-repeat; background-size: 100% 36%; background-position: 0 90%; padding: 0 6px; border-radius: 4px; }
      p.sub { margin-top: 16px; font-size: 26px; color: #3A4254; font-weight: 600; }
      .chips { display: flex; gap: 12px; margin-top: 24px; flex-wrap: wrap; }
      .chips span { font-size: 20px; font-weight: 700; padding: 9px 18px; border-radius: 999px; border: 1px solid #EAE4D9; background: #FFFFFF; color: #3A4254; }
      .chips span:nth-child(1) { background: #FFF1EB; border-color: #F6D5C6; color: #A6441E; }
      .chips span:nth-child(2) { background: #EAF7F2; border-color: #C2E3D7; color: #17614E; }
      .chips span:nth-child(3) { background: #FFF8E6; border-color: #EFDFB7; color: #755310; }
      .chips span:nth-child(4) { background: #F2EEFF; border-color: #D8CFF5; color: #56418E; }
      .chips span:nth-child(5) { background: #ECF5FF; border-color: #C6DBF5; color: #1F548C; }
      .num { position: absolute; right: 64px; top: 36px; font-family: "Noto Serif CJK KR", serif; font-size: 132px; font-weight: 900; color: rgba(46,53,80,0.10); letter-spacing: -5px; }
    </style></head><body><div class="wrap">
      <div class="num">2027</div>
      <div>
        <div class="brand"><span class="mark"><svg width="38" height="38" viewBox="0 0 48 48"><path d="M24 37V23" stroke="#FFF8F0" stroke-width="4.5" stroke-linecap="round"/><path d="M24 24.5c0-6.8 5-11 12-11 0 6.8-4.4 11.8-12 11Z" fill="#FFF8F0"/><path d="M24 30c0-6-4.2-10.2-11-10.2 0 6 4.2 10.2 11 10.2Z" fill="#F7B99B"/></svg></span>육아지원금 계산기</div>
        <div class="eyebrow">2027 육아·출산 지원금 모의계산 · 무료</div>
        <h1>2027년 우리 아이,<br>정부 지원금 <em>얼마나</em> 받을까?</h1>
        <p class="sub">아이맞이지원금 · 아동기본수당 · 첫만남이용권 · 부모급여 · 아동수당 · 육아휴직 급여</p>
      </div>
      <div class="chips"><span>첫째 1,000만원 ~</span><span>아동기본수당 월 20만원</span><span>육아휴직 최대 월 250만원</span><span>6+6 최대 450만원</span></div>
    </div></body></html>"""
    page = browser.new_page(viewport={"width": 1200, "height": 630}, device_scale_factor=1)
    page.set_content(html, wait_until="load")
    page.wait_for_timeout(150)
    page.screenshot(path=path)
    page.close()


# ============================================================================
# 계산 로직 대조 케이스 (Python이 독립적으로 계산한 기대값, 단위: 원)
# ============================================================================
def pure_cases():
    cases = []

    def add(cid, name, inp, exp, now=TODAY):
        cases.append({"id": cid, "name": name, "input": inp, "expect": exp, "now": now})

    W = 10000  # 만원

    # ---- 2027년 개편(아이맞이지원금·아동기본수당) : 보건복지부 공표 금액 ----
    add("new.first.home", "2027.01 출생 첫째·가정양육·기본지역 = 4,840만원 (복지부 Q&A)",
        {"order": "first", "status": "prenatal", "dueMonth": "2027-01", "region": "basic", "care": "home"},
        {"regime": "new", "total": 4840 * W, "lump": 1000 * W, "monthly": 3840 * W, "leave": 0,
         "cash": 3280 * W, "nonCash": 1560 * W,
         "bands": [["age01", 24, 50 * W, 1200 * W], ["age2", 132, 20 * W, 2640 * W]]})
    add("new.second.home", "2027.01 출생 둘째·가정양육·기본지역 = 5,040만원 (복지부 Q&A)",
        {"order": "second", "status": "prenatal", "dueMonth": "2027-01", "region": "basic", "care": "home"},
        {"regime": "new", "total": 5040 * W, "lump": 1200 * W, "monthly": 3840 * W, "leave": 0,
         "cash": 3480 * W, "nonCash": 1560 * W})
    add("new.third.home", "2027.01 출생 셋째 이상·가정양육·기본지역 = 5,340만원 (복지부 Q&A)",
        {"order": "third", "status": "prenatal", "dueMonth": "2027-01", "region": "basic", "care": "home"},
        {"regime": "new", "total": 5340 * W, "lump": 1500 * W, "monthly": 3840 * W, "leave": 0,
         "cash": 3780 * W, "nonCash": 1560 * W})
    add("new.first.priority", "2027.01 출생 첫째·가정양육·우대지역 = 6,900만원 (복지부 Q&A)",
        {"order": "first", "status": "prenatal", "dueMonth": "2027-01", "region": "priority", "care": "home"},
        {"regime": "new", "total": 6900 * W, "lump": 1500 * W, "monthly": 5400 * W, "leave": 0,
         "cash": 4560 * W, "nonCash": 2340 * W,
         "bands": [["age01", 24, 60 * W, 1440 * W], ["age2", 132, 30 * W, 3960 * W]]})
    add("new.second.priority", "2027.01 출생 둘째·우대지역 = 7,100만원 (복지부 Q&A)",
        {"order": "second", "status": "prenatal", "dueMonth": "2027-01", "region": "priority", "care": "home"},
        {"regime": "new", "total": 7100 * W, "lump": 1700 * W, "monthly": 5400 * W})
    add("new.third.priority", "2027.01 출생 셋째 이상·우대지역 = 7,400만원 (복지부 Q&A)",
        {"order": "third", "status": "prenatal", "dueMonth": "2027-01", "region": "priority", "care": "home"},
        {"regime": "new", "total": 7400 * W, "lump": 2000 * W, "monthly": 5400 * W})
    add("new.first.daycare", "2027.01 출생 첫째·어린이집·기본지역 = 4,120만원 (가산금 없음)",
        {"order": "first", "status": "prenatal", "dueMonth": "2027-01", "region": "basic", "care": "daycare"},
        {"regime": "new", "total": 4120 * W, "lump": 1000 * W, "monthly": 3120 * W, "leave": 0,
         "cash": 2560 * W, "nonCash": 1560 * W,
         "bands": [["age01", 24, 20 * W, 480 * W], ["age2", 132, 20 * W, 2640 * W]]})
    add("new.first.daycare.priority", "2027.01 출생 첫째·어린이집·우대지역 = 1,500 + 4,680 = 6,180만원",
        {"order": "first", "status": "prenatal", "dueMonth": "2027-01", "region": "priority", "care": "daycare"},
        {"regime": "new", "total": 6180 * W, "lump": 1500 * W, "monthly": 4680 * W,
         "cash": 1500 * W + 156 * 15 * W, "nonCash": 156 * 15 * W})
    add("new.jan_jun.2027-03", "2027.03 출생(1~6월) = 개편 총액 + 7월 차액 정산 안내",
        {"order": "first", "status": "prenatal", "dueMonth": "2027-03", "region": "basic", "care": "home"},
        {"regime": "new", "total": 4840 * W, "noticeIncludes": ["2027년 1~6월", "차액"]})
    add("new.2027-07", "2027.07 출생 = 개편 기준 (차액 정산 안내 없음)",
        {"order": "first", "status": "prenatal", "dueMonth": "2027-07", "region": "basic", "care": "home"},
        {"regime": "new", "total": 4840 * W, "noticeExcludes": ["1~6월 출생아는"]})

    # ---- 현행(2026.12.31 이전 출생아) ----
    add("old.dec.first.home", "2026.12 출생 첫째·가정양육·수도권 = 200 + 1,800 + 1,560 = 3,560만원",
        {"order": "first", "status": "prenatal", "dueMonth": "2026-12", "region": "metro", "care": "home"},
        {"regime": "current", "total": 3560 * W, "lump": 200 * W, "monthly": 3360 * W, "leave": 0,
         "cash": 3360 * W, "nonCash": 200 * W,
         "bands": [["age0", 12, 110 * W, 1320 * W], ["age1", 12, 60 * W, 720 * W], ["age2", 132, 10 * W, 1320 * W]]})
    add("old.dec.second.home", "2026.12 출생 둘째·가정양육·수도권 = 300 + 1,800 + 1,560 = 3,660만원",
        {"order": "second", "status": "prenatal", "dueMonth": "2026-12", "region": "metro", "care": "home"},
        {"regime": "current", "total": 3660 * W, "lump": 300 * W, "monthly": 3360 * W})
    add("old.dec.first.daycare", "2026.12 출생 첫째·어린이집·수도권 = 총 3,560만원, 현금 2,059.2만원(0세 차액 41.6만)",
        {"order": "first", "status": "prenatal", "dueMonth": "2026-12", "region": "metro", "care": "daycare"},
        {"regime": "current", "total": 3560 * W, "lump": 200 * W, "monthly": 3360 * W,
         "cash": 416000 * 12 + 1560 * W, "nonCash": 200 * W + 13008000, "noticeIncludes": ["41.6만원", "차액"]})
    add("old.dec.second.daycare", "2026.12 출생 둘째·어린이집·수도권 = 총 3,660만원, 현금 2,059.2만원, 바우처 300만원",
        {"order": "second", "status": "prenatal", "dueMonth": "2026-12", "region": "metro", "care": "daycare"},
        {"regime": "current", "total": 3660 * W, "lump": 300 * W, "monthly": 3360 * W,
         "cash": 416000 * 12 + 1560 * W, "nonCash": 300 * W + 13008000})
    add("old.dec.nonmetro", "2026.12 출생 첫째·가정양육·비수도권 = 아동수당 10.5만×156 = 3,638만원",
        {"order": "first", "status": "prenatal", "dueMonth": "2026-12", "region": "nonmetro", "care": "home"},
        {"regime": "current", "total": 3638 * W, "lump": 200 * W, "monthly": 3438 * W})
    add("old.dec.disadv_u", "2026.12 출생 첫째·가정양육·인구감소지역 우대 = 아동수당 11만×156 = 3,716만원",
        {"order": "first", "status": "prenatal", "dueMonth": "2026-12", "region": "disadv_u", "care": "home"},
        {"regime": "current", "total": 3716 * W, "lump": 200 * W, "monthly": 3516 * W})
    add("old.dec.disadv_s", "2026.12 출생 첫째·가정양육·인구감소지역 특별 = 아동수당 12만×156 = 3,872만원",
        {"order": "first", "status": "prenatal", "dueMonth": "2026-12", "region": "disadv_s", "care": "home"},
        {"regime": "current", "total": 3872 * W, "lump": 200 * W, "monthly": 3672 * W, "noticeIncludes": ["지역사랑상품권"]})

    # ---- 기존 출생아(현재 월령) ----
    add("old.born.12m", "현재 12개월(2025.12생) = 부모급여 1세 12개월 600 + 아동수당 144개월 1,440 = 2,040만원",
        {"order": "first", "status": "born", "ageMonths": 12, "region": "metro", "care": "home"},
        {"regime": "current", "total": 2040 * W, "lump": 0, "monthly": 2040 * W, "leave": 0,
         "bands": [["age1", 12, 60 * W, 720 * W], ["age2", 132, 10 * W, 1320 * W]]})
    add("old.born.12m.pending", "현재 12개월 + 첫만남이용권 미수령 체크 = 2,040 + 200 = 2,240만원",
        {"order": "first", "status": "born", "ageMonths": 12, "region": "metro", "care": "home", "voucherPending": True},
        {"regime": "current", "total": 2240 * W, "lump": 200 * W, "monthly": 2040 * W})
    add("old.born.25m", "현재 25개월 = 부모급여 종료, 아동수당 131개월 1,310만원",
        {"order": "first", "status": "born", "ageMonths": 25, "region": "metro", "care": "home"},
        {"regime": "current", "total": 1310 * W, "lump": 0, "monthly": 1310 * W,
         "bands": [["age2", 131, 10 * W, 1310 * W]]})
    add("old.born.25m.pending", "현재 25개월 + 첫만남 체크 = 2년 지나 대상 아님(0원 유지 + 안내)",
        {"order": "first", "status": "born", "ageMonths": 25, "region": "metro", "care": "home", "voucherPending": True},
        {"regime": "current", "total": 1310 * W, "lump": 0, "noticeIncludes": ["2년이 지나"]})
    add("old.born.0m", "현재 0개월(2026.12생) = 1,200 + 600 + 1,560 = 3,360만원 (일시금 제외)",
        {"order": "first", "status": "born", "ageMonths": 0, "region": "metro", "care": "home"},
        {"regime": "current", "total": 3360 * W, "lump": 0, "monthly": 3360 * W})
    add("old.born.0m.pending", "현재 0개월 + 첫만남 미수령 체크 = 3,560만원",
        {"order": "first", "status": "born", "ageMonths": 0, "region": "metro", "care": "home", "voucherPending": True},
        {"regime": "current", "total": 3560 * W, "lump": 200 * W})
    add("old.born.107m", "현재 107개월(만 8세 11개월) = 아동수당 49개월 490만원",
        {"order": "first", "status": "born", "ageMonths": 107, "region": "metro", "care": "home"},
        {"regime": "current", "total": 490 * W, "lump": 0, "monthly": 490 * W})

    # ---- 2027년 이후 출생아가 이미 태어난 경우(미래 방문 시나리오, now 고정) ----
    add("new.born.6m", "2027.08 시점 현재 6개월(2027.02생) = 아동기본수당 150개월 3,000 + 가산금 18개월 540 = 3,540만원",
        {"order": "first", "status": "born", "ageMonths": 6, "region": "basic", "care": "home"},
        {"regime": "new", "total": 3540 * W, "lump": 0, "monthly": 3540 * W,
         "bands": [["age01", 18, 50 * W, 900 * W], ["age2", 132, 20 * W, 2640 * W]]}, now="2027-08-15")
    add("new.born.6m.pending", "2027.08 시점 현재 6개월 + 아이맞이지원금 미수령 체크 = 3,540 + 1,000 = 4,540만원",
        {"order": "first", "status": "born", "ageMonths": 6, "region": "basic", "care": "home", "voucherPending": True},
        {"regime": "new", "total": 4540 * W, "lump": 1000 * W, "monthly": 3540 * W}, now="2027-08-15")
    add("new.born.0m.priority", "2027.02 시점 현재 0개월·우대지역 = 1,500 + 5,400 = 6,900만원",
        {"order": "first", "status": "born", "ageMonths": 0, "region": "priority", "care": "home", "voucherPending": True},
        {"regime": "new", "total": 6900 * W, "lump": 1500 * W, "monthly": 5400 * W}, now="2027-02-01")

    # ---- 육아휴직 급여 일반 ----
    add("leave.single.300.12", "육아휴직 일반: 통상임금 300만·12개월 = 3×250 + 3×200 + 6×160 = 2,310만원",
        {"order": "first", "status": "prenatal", "dueMonth": "2027-01", "region": "basic", "care": "home",
         "leave": "single", "wage": 3000000, "months": 12},
        {"regime": "new", "leave": 2310 * W, "total": 7150 * W,
         "leaveEntries": [[250 * W, 250 * W, 250 * W, 200 * W, 200 * W, 200 * W, 160 * W, 160 * W, 160 * W, 160 * W, 160 * W, 160 * W]]})
    add("leave.single.200.12", "육아휴직 일반: 통상임금 200만·12개월 = 3×200 + 3×200 + 6×160 = 2,160만원",
        {"order": "first", "status": "prenatal", "dueMonth": "2027-01", "region": "basic", "care": "home",
         "leave": "single", "wage": 2000000, "months": 12},
        {"leave": 2160 * W, "leaveEntries": [[200 * W] * 6 + [160 * W] * 6]})
    add("leave.single.150.12", "육아휴직 일반: 통상임금 150만·12개월 = 6×150 + 6×120 = 1,620만원",
        {"order": "first", "status": "prenatal", "dueMonth": "2027-01", "region": "basic", "care": "home",
         "leave": "single", "wage": 1500000, "months": 12},
        {"leave": 1620 * W, "leaveEntries": [[150 * W] * 6 + [120 * W] * 6]})
    add("leave.single.80.12", "육아휴직 일반: 통상임금 80만·12개월 = 6×80 + 6×70(하한) = 900만원",
        {"order": "first", "status": "prenatal", "dueMonth": "2027-01", "region": "basic", "care": "home",
         "leave": "single", "wage": 800000, "months": 12},
        {"leave": 900 * W, "leaveEntries": [[80 * W] * 6 + [70 * W] * 6]})
    add("leave.single.250.12", "육아휴직 일반: 통상임금 250만·12개월 = 3×250 + 3×200 + 6×160 = 2,310만원",
        {"order": "first", "status": "prenatal", "dueMonth": "2027-01", "region": "basic", "care": "home",
         "leave": "single", "wage": 2500000, "months": 12},
        {"leave": 2310 * W})
    add("leave.single.6m", "육아휴직 일반: 통상임금 250만·6개월 = 3×250 + 3×200 = 1,350만원",
        {"order": "first", "status": "prenatal", "dueMonth": "2027-01", "region": "basic", "care": "home",
         "leave": "single", "wage": 2500000, "months": 6},
        {"leave": 1350 * W})
    add("leave.single.odd", "육아휴직 일반: 통상임금 2,333,333원·12개월 = 3×2,333,333 + 3×2,000,000 + 6×1,600,000 = 22,599,999원",
        {"order": "first", "status": "prenatal", "dueMonth": "2027-01", "region": "basic", "care": "home",
         "leave": "single", "wage": 2333333, "months": 12},
        {"leave": 22599999,
         "leaveEntries": [[2333333, 2333333, 2333333, 2000000, 2000000, 2000000, 1600000, 1600000, 1600000, 1600000, 1600000, 1600000]]})
    add("leave.single.100.12", "육아휴직 일반: 통상임금 100만·12개월 = 6×100 + 6×80 = 1,080만원",
        {"order": "first", "status": "prenatal", "dueMonth": "2027-01", "region": "basic", "care": "home",
         "leave": "single", "wage": 1000000, "months": 12},
        {"leave": 1080 * W, "leaveEntries": [[100 * W] * 6 + [80 * W] * 6]})

    # ---- 6+6 부모육아휴직제 ----
    add("leave.66.500.6", "6+6: 부모 각 500만·6개월 = 각 2,000만, 합 4,000만원",
        {"order": "first", "status": "prenatal", "dueMonth": "2027-01", "region": "basic", "care": "home",
         "leave": "both66", "wageA": 5000000, "monthsA": 6, "wageB": 5000000, "monthsB": 6},
        {"leave": 4000 * W, "eligible66": True,
         "leaveEntries": [[250 * W, 250 * W, 300 * W, 350 * W, 400 * W, 450 * W],
                          [250 * W, 250 * W, 300 * W, 350 * W, 400 * W, 450 * W]]})
    add("leave.66.300.6", "6+6: 부모 각 300만·6개월 = 각 1,700만 (250+250+300+300+300+300), 합 3,400만원",
        {"order": "first", "status": "prenatal", "dueMonth": "2027-01", "region": "basic", "care": "home",
         "leave": "both66", "wageA": 3000000, "monthsA": 6, "wageB": 3000000, "monthsB": 6},
        {"leave": 3400 * W, "eligible66": True,
         "leaveEntries": [[250 * W, 250 * W, 300 * W, 300 * W, 300 * W, 300 * W],
                          [250 * W, 250 * W, 300 * W, 300 * W, 300 * W, 300 * W]]})
    add("leave.66.400.6", "6+6: 부모 각 400만·6개월 = 각 1,950만 (250+250+300+350+400+400), 합 3,900만원",
        {"order": "first", "status": "prenatal", "dueMonth": "2027-01", "region": "basic", "care": "home",
         "leave": "both66", "wageA": 4000000, "monthsA": 6, "wageB": 4000000, "monthsB": 6},
        {"leave": 3900 * W, "eligible66": True,
         "leaveEntries": [[250 * W, 250 * W, 300 * W, 350 * W, 400 * W, 400 * W],
                          [250 * W, 250 * W, 300 * W, 350 * W, 400 * W, 400 * W]]})
    add("leave.66.12m", "6+6: 부 500만·12개월(2,960만) + 모 400만·12개월(2,910만) = 5,870만원",
        {"order": "first", "status": "prenatal", "dueMonth": "2027-01", "region": "basic", "care": "home",
         "leave": "both66", "wageA": 5000000, "monthsA": 12, "wageB": 4000000, "monthsB": 12},
        {"leave": 5870 * W, "eligible66": True,
         "leaveEntries": [[250 * W, 250 * W, 300 * W, 350 * W, 400 * W, 450 * W] + [160 * W] * 6,
                          [250 * W, 250 * W, 300 * W, 350 * W, 400 * W, 400 * W] + [160 * W] * 6]})
    add("leave.66.uneven", "6+6 공통기간만 특례: 부 500만·6개월 + 모 500만·3개월 = 부 1,400만(800+600) + 모 800만 = 2,200만원",
        {"order": "first", "status": "prenatal", "dueMonth": "2027-01", "region": "basic", "care": "home",
         "leave": "both66", "wageA": 5000000, "monthsA": 6, "wageB": 5000000, "monthsB": 3},
        {"leave": 2200 * W, "eligible66": True,
         "leaveEntries": [[250 * W, 250 * W, 300 * W, 200 * W, 200 * W, 200 * W],
                          [250 * W, 250 * W, 300 * W]],
         "noticeIncludes": ["공통으로 사용한 3개월"]})
    add("leave.66.floor", "6+6 하한 70만: 부모 각 60만·6개월 = 각 420만원",
        {"order": "first", "status": "prenatal", "dueMonth": "2027-01", "region": "basic", "care": "home",
         "leave": "both66", "wageA": 600000, "monthsA": 6, "wageB": 600000, "monthsB": 6},
        {"leave": 840 * W, "eligible66": True,
         "leaveEntries": [[70 * W] * 6, [70 * W] * 6]})
    add("leave.66.ineligible", "6+6 요건 미충족(생후 20개월) = 일반 기준 27,000,000원 + 안내",
        {"order": "first", "status": "born", "ageMonths": 20, "region": "metro", "care": "home",
         "leave": "both66", "wageA": 5000000, "monthsA": 6, "wageB": 5000000, "monthsB": 6},
        {"regime": "current", "leave": 2700 * W, "eligible66": False,
         "noticeIncludes": ["18개월", "일반 육아휴직 급여"]})

    # ---- 지역값 보정 ----
    add("region.fallback.new", "개편 제도에서 현행 지역값(metro) → 기본지역으로 보정 (4,840만원)",
        {"order": "first", "status": "prenatal", "dueMonth": "2027-01", "region": "metro", "care": "home"},
        {"regime": "new", "region": "basic", "total": 4840 * W})
    add("region.fallback.old", "현행 제도에서 개편 지역값(basic) → 수도권으로 보정 (3,560만원)",
        {"order": "first", "status": "prenatal", "dueMonth": "2026-12", "region": "basic", "care": "home"},
        {"regime": "current", "region": "metro", "total": 3560 * W})

    return cases


def main():
    os.makedirs(PREVIEWS, exist_ok=True)
    port = free_port()
    base_url = f"http://127.0.0.1:{port}/"
    base_origin = f"http://127.0.0.1:{port}"
    srv = subprocess.Popen(
        [sys.executable, "-m", "http.server", str(port), "--bind", "127.0.0.1", "--directory", ROOT],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    started_at = datetime.now(KST).isoformat(timespec="seconds")
    tracker = ConsoleTracker(base_origin)

    try:
        if not wait_port(port):
            raise RuntimeError("local http server did not start")

        # ------------------------------------------------------------------
        # 0. 로컬 서버 정적 파일 확인
        # ------------------------------------------------------------------
        with urllib.request.urlopen(base_url, timeout=5) as r:
            html = r.read().decode("utf-8", "ignore")
        check("server.serves", "로컬 HTTP 서버가 index.html 서빙", "2027 육아·출산 지원금 계산기" in html and 'id="calc-form"' in html, base_url)
        check("static.google_site_verification", "index.html google-site-verification 메타 태그 보존",
              '<meta name="google-site-verification" content="mgAqCzNkf-Hafx-MFRhesnmiX5JUXHTx2pTtI01GIb0" />' in html,
              "mgAqCzNkf-Hafx-MFRhesnmiX5JUXHTx2pTtI01GIb0")

        with urllib.request.urlopen(base_url + "config.js", timeout=5) as r:
            config_js = r.read().decode("utf-8", "ignore")
        kit_block_m = re.search(r"paidKit:\s*\{([\s\S]*?)\n\s*\}", config_js)
        kit_block = kit_block_m.group(1) if kit_block_m else ""
        check("config.paidKit_active",
              "config.js paidKit 라이브 활성(enabled:true) + AI 부수익 진단기 배지·제목·설명·링크·CTA(가격표 없음)",
              bool(kit_block) and "enabled: true" in kit_block
              and "badge: '육아 중 부수익 루트'" in kit_block
              and "title: '육아하면서 하루 1시간, 나에게 맞는 AI 부수익 루트 찾기'" in kit_block
              and "description: '얼굴·인스타 공개 없이 집에서 시작할 수 있는 AI 부업 유형을 6문항 1분 진단으로 확인해 보세요.'" in kit_block
              and "url: 'https://koreansumilim.github.io/ai-income-finder/'" in kit_block
              and "ctaLabel: '1분 무료 진단 해보기'" in kit_block
              and "9,900원" not in kit_block,
              "paidKit → ai-income-finder 연결")
        cp_block_m = re.search(r"coupangBanner:\s*\{([\s\S]*?)\n\s*\}", config_js)
        cp_block = cp_block_m.group(1) if cp_block_m else ""
        cm_block_m = re.search(r"coupangMidBanner:\s*\{([\s\S]*?)\n\s*\}", config_js)
        cm_block = cm_block_m.group(1) if cm_block_m else ""
        official_disclosure = "이 포스팅은 쿠팡 파트너스 활동의 일환으로, 이에 따른 일정액의 수수료를 제공받습니다."
        check("config.coupang_mid_active",
              "config.js coupangMidBanner 라이브 활성(enabled:true) + 지정 kicker·제목·설명·단축 링크·CTA + 공식 대가성 문구",
              bool(cm_block) and "enabled: true" in cm_block
              and "kicker: '💡 육아 준비물 같이 챙기기'" in cm_block
              and "title: '출산·육아 준비물, 미리 챙겨 두면 덜 허둥대요'" in cm_block
              and "description: '코멧 퓨어 라이트 아기물티슈 캡형 120매 10개 — 매일 몇 장씩 쓰는 소모품이라 미리 챙겨 두면 편해요.'" in cm_block
              and "url: 'https://link.coupang.com/a/jB68aTwTvw'" in cm_block
              and "ctaLabel: '물티슈 살펴보기'" in cm_block
              and "badge:" not in cm_block
              and ("disclosure: '" + official_disclosure + "'") in cm_block,
              "coupangMidBanner → 물티슈")
        check("config.coupang_active",
              "config.js coupangBanner 라이브 활성(enabled:true) + 지정 제목·설명·단축 링크·CTA + 공식 대가성 문구",
              bool(cp_block) and "enabled: true" in cp_block
              and "title: '목욕 시간이 편해지는 육아템 · 아토팜 탑투토 워시'" in cp_block
              and "description: '아토팜 탑투토 워시 460ml — 아기 목욕 시간에 부담 없는 순한 세정제'" in cp_block
              and "url: 'https://link.coupang.com/a/jB7nvyfiEK'" in cp_block
              and "ctaLabel: '쿠팡에서 보기'" in cp_block
              and ("disclosure: '" + official_disclosure + "'") in cp_block,
              "coupangBanner → 아토팜 워시")
        with urllib.request.urlopen(base_url + "app.js", timeout=5) as r:
            app_js = r.read().decode("utf-8", "ignore")
        check("content.coupang_disclosure_unified",
              "쿠팡 파트너스 대가성 문구가 공식 문구로 통일(index.html·app.js·config.js에 옛 문구 없음)",
              official_disclosure in config_js and "이 페이지는 쿠팡 파트너스" not in config_js
              and "이 페이지는 쿠팡 파트너스" not in app_js and "이 페이지는 쿠팡 파트너스" not in html
              and config_js.count("disclosure:") == 2,
              official_disclosure)
        check("config.siteUrl_deploy",
              "config.js siteUrl이 배포 주소(koreansumilim.github.io/baby-benefit-calc/)로 설정됨",
              re.search(r"siteUrl:\s*'https://koreansumilim\.github\.io/baby-benefit-calc/'", config_js) is not None,
              "siteUrl: https://koreansumilim.github.io/baby-benefit-calc/")

        with urllib.request.urlopen(base_url + "robots.txt", timeout=5) as r:
            robots_txt = r.read().decode("utf-8", "ignore")
        check("static.robots", "robots.txt 존재 · 검색 크롤링 허용", "User-agent" in robots_txt and "Allow" in robots_txt, robots_txt.strip().replace("\n", " | ")[:80])

        with sync_playwright() as p:
            browser = p.chromium.launch(args=["--no-sandbox"])

            # ================================================================
            # A. 데스크톱 1280 — 랜딩 · SEO · 초기 상태
            # ================================================================
            ctx_d = browser.new_context(viewport={"width": 1280, "height": 900}, device_scale_factor=1)
            ctx_d.add_init_script(NO_SMOOTH_SCROLL)
            ctx_d.grant_permissions(["clipboard-read", "clipboard-write"], origin=base_origin)
            page = ctx_d.new_page()
            tracker.attach(page, "desktop")
            page.goto(base_url, wait_until="networkidle")

            seo = page.evaluate(
                """() => {
                    const m = (sel) => { const el = document.querySelector(sel); return el ? (el.getAttribute('content') || el.getAttribute('href') || el.textContent) : null; };
                    const ld = Array.from(document.querySelectorAll('script[type="application/ld+json"]')).map(s => { try { return JSON.parse(s.textContent); } catch(e) { return null; } }).filter(Boolean);
                    const faqLd = ld.find(x => x['@type'] === 'FAQPage');
                    const appLd = ld.find(x => x['@type'] === 'WebApplication');
                    return {
                        lang: document.documentElement.lang,
                        title: document.title,
                        desc: m('meta[name="description"]'),
                        keywords: m('meta[name="keywords"]'),
                        ogTitle: m('meta[property="og:title"]'),
                        ogDesc: m('meta[property="og:description"]'),
                        ogImage: m('meta[property="og:image"]'),
                        ogUrlExists: !!document.querySelector('meta[property="og:url"]'),
                        ogType: m('meta[property="og:type"]'),
                        ogLocale: m('meta[property="og:locale"]'),
                        twCard: m('meta[name="twitter:card"]'),
                        twTitle: m('meta[name="twitter:title"]'),
                        canonicalExists: !!document.querySelector('link[rel="canonical"]'),
                        viewport: m('meta[name="viewport"]'),
                        faqCount: faqLd ? faqLd.mainEntity.length : 0,
                        faqValid: faqLd ? faqLd.mainEntity.every(q => q['@type'] === 'Question' && q.name && q.acceptedAnswer && q.acceptedAnswer['@type'] === 'Answer' && q.acceptedAnswer.text.length > 30) : false,
                        faqQuestions: faqLd ? faqLd.mainEntity.map(q => q.name) : [],
                        appLd: !!appLd,
                        ldCount: ld.length,
                        h1: document.querySelector('h1') ? document.querySelector('h1').innerText.replace(/\\s+/g, ' ') : '',
                        faqDetails: document.querySelectorAll('.faq-item').length,
                        faqSummaryTexts: Array.from(document.querySelectorAll('.faq-item summary')).map(s => s.textContent.trim()),
                        disclaimer: document.querySelector('#disclaimer .disclaimer-text') ? document.querySelector('#disclaimer .disclaimer-text').textContent.trim() : '',
                        officialLinks: Array.from(document.querySelectorAll('#disclaimer .official-links a')).map(a => a.href),
                        sourceItems: document.querySelectorAll('.source-list li').length,
                        sourceText: document.querySelector('#sources') ? document.querySelector('#sources').innerText.replace(/\\s+/g, ' ') : '',
                        footerText: document.querySelector('.site-footer') ? document.querySelector('.site-footer').innerText.replace(/\\s+/g, ' ') : '',
                        slotKitHidden: document.getElementById('paid-kit-slot').hidden,
                        slotKitState: document.getElementById('paid-kit-slot').getAttribute('data-slot-state'),
                        kitBadge: document.querySelector('.promo-kit .promo-badge') ? document.querySelector('.promo-kit .promo-badge').textContent : '',
                        kitTitle: document.querySelector('.promo-kit .promo-title') ? document.querySelector('.promo-kit .promo-title').textContent : '',
                        kitDesc: document.querySelector('.promo-kit .promo-desc') ? document.querySelector('.promo-kit .promo-desc').textContent : '',
                        kitNote: document.querySelector('.promo-kit .promo-note') ? document.querySelector('.promo-kit .promo-note').textContent : '',
                        kitPrice: document.querySelector('.promo-kit .promo-price') ? document.querySelector('.promo-kit .promo-price').textContent : '',
                        kitBullets: document.querySelectorAll('.promo-kit .promo-bullets li').length,
                        kitHref: document.getElementById('paid-kit-cta') ? document.getElementById('paid-kit-cta').getAttribute('href') : '',
                        kitTarget: document.getElementById('paid-kit-cta') ? document.getElementById('paid-kit-cta').getAttribute('target') : '',
                        kitRel: document.getElementById('paid-kit-cta') ? document.getElementById('paid-kit-cta').getAttribute('rel') : '',
                        kitCta: document.getElementById('paid-kit-cta') ? document.getElementById('paid-kit-cta').textContent : '',
                        kitRect: document.querySelector('.promo-kit') ? (() => { const r = document.querySelector('.promo-kit').getBoundingClientRect(); return {x: Math.round(r.x), top: Math.round(r.top), bottom: Math.round(r.bottom), w: Math.round(r.width), h: Math.round(r.height)}; })() : null,
                        cpRect: document.querySelector('.promo-coupang') ? (() => { const r = document.querySelector('.promo-coupang').getBoundingClientRect(); return {x: Math.round(r.x), top: Math.round(r.top), bottom: Math.round(r.bottom), w: Math.round(r.width), h: Math.round(r.height)}; })() : null,
                        slotCpHidden: document.getElementById('coupang-banner-slot').hidden,
                        slotCpState: document.getElementById('coupang-banner-slot').getAttribute('data-slot-state'),
                        cpTitle: document.querySelector('.promo-coupang .promo-title') ? document.querySelector('.promo-coupang .promo-title').textContent : '',
                        cpDesc: document.querySelector('.promo-coupang .promo-desc') ? document.querySelector('.promo-coupang .promo-desc').textContent : '',
                        cpBadge: document.querySelector('.promo-coupang .promo-badge') ? document.querySelector('.promo-coupang .promo-badge').textContent : '',
                        cpHref: document.querySelector('#coupang-cta') ? document.querySelector('#coupang-cta').getAttribute('href') : '',
                        cpTarget: document.querySelector('#coupang-cta') ? document.querySelector('#coupang-cta').getAttribute('target') : '',
                        cpRel: document.querySelector('#coupang-cta') ? document.querySelector('#coupang-cta').getAttribute('rel') : '',
                        cpCta: document.querySelector('#coupang-cta') ? document.querySelector('#coupang-cta').textContent : '',
                        cpDisclosure: document.querySelector('#coupang-disclosure') ? document.querySelector('#coupang-disclosure').textContent : '',
                        cpHtml: document.getElementById('coupang-banner-slot').innerHTML,
                        cmRect: document.querySelector('.tip-pick') ? (() => { const r = document.querySelector('.tip-pick').getBoundingClientRect(); return {x: Math.round(r.x), top: Math.round(r.top), bottom: Math.round(r.bottom), w: Math.round(r.width), h: Math.round(r.height)}; })() : null,
                        formCardRect: document.querySelector('.form-card') ? (() => { const r = document.querySelector('.form-card').getBoundingClientRect(); return {x: Math.round(r.x), top: Math.round(r.top), bottom: Math.round(r.bottom), w: Math.round(r.width), h: Math.round(r.height)}; })() : null,
                        resCardRect: document.getElementById('result-card') ? (() => { const r = document.getElementById('result-card').getBoundingClientRect(); return {x: Math.round(r.x), top: Math.round(r.top), bottom: Math.round(r.bottom), w: Math.round(r.width), h: Math.round(r.height)}; })() : null,
                        slotCmHidden: document.getElementById('coupang-mid-slot').hidden,
                        slotCmState: document.getElementById('coupang-mid-slot').getAttribute('data-slot-state'),
                        cmTag: document.querySelector('#coupang-mid-card') ? document.querySelector('#coupang-mid-card').tagName : '',
                        cmKicker: document.querySelector('.tip-pick .tip-pick-kicker') ? document.querySelector('.tip-pick .tip-pick-kicker').textContent : '',
                        cmTitle: document.querySelector('.tip-pick .tip-pick-title') ? document.querySelector('.tip-pick .tip-pick-title').textContent : '',
                        cmDesc: document.querySelector('.tip-pick .tip-pick-desc') ? document.querySelector('.tip-pick .tip-pick-desc').textContent : '',
                        cmHref: document.querySelector('#coupang-mid-card') ? document.querySelector('#coupang-mid-card').getAttribute('href') : '',
                        cmTarget: document.querySelector('#coupang-mid-card') ? document.querySelector('#coupang-mid-card').getAttribute('target') : '',
                        cmRel: document.querySelector('#coupang-mid-card') ? document.querySelector('#coupang-mid-card').getAttribute('rel') : '',
                        cmCta: document.querySelector('#coupang-mid-cta') ? document.querySelector('#coupang-mid-cta').textContent.trim() : '',
                        cmPartner: document.querySelector('#coupang-mid-card') ? document.querySelector('#coupang-mid-card').textContent.includes('쿠팡 파트너스') : false,
                        cmBadgeCount: document.querySelectorAll('#coupang-mid-card .promo-badge').length,
                        cmFootFont: document.querySelector('.tip-pick-foot') ? getComputedStyle(document.querySelector('.tip-pick-foot')).fontSize : '',
                        cmDisclosure: document.querySelector('#coupang-mid-disclosure') ? document.querySelector('#coupang-mid-disclosure').textContent : ''
                    };
                }"""
            )
            metrics["seo"] = seo
            check("seo.lang_title", "lang=ko · title에 2027·육아·출산·지원금·계산기 포함",
                  seo["lang"] == "ko" and all(k in seo["title"] for k in ["2027", "육아", "출산", "지원금", "계산기", "육아휴직"]),
                  seo["title"])
            check("seo.description", "meta description 80~180자 · 핵심 키워드 포함",
                  80 <= len(seo["desc"] or "") <= 180 and all(k in (seo["desc"] or "") for k in ["2027", "아이맞이지원금", "아동기본수당", "육아휴직"]),
                  f"{len(seo['desc'] or '')}자")
            check("seo.keywords", "meta keywords에 주요 검색어 포함",
                  all(k in (seo["keywords"] or "") for k in ["2027", "출산 지원금 계산기", "아이맞이지원금", "아동기본수당", "부모급여", "아동수당", "육아휴직"]),
                  (seo["keywords"] or "")[:70])
            check("seo.og", "OG 태그(type·title·description·image·locale·url) + twitter card",
                  seo["ogType"] == "website" and seo["ogTitle"] and seo["ogDesc"] and seo["ogImage"] and seo["ogLocale"] == "ko_KR"
                  and seo["ogUrlExists"] and seo["twCard"] == "summary_large_image" and seo["twTitle"] and seo["canonicalExists"],
                  f"{seo['ogTitle'][:40]} / {seo['ogImage']}")
            check("seo.viewport", "viewport 메타 존재", "width=device-width" in (seo["viewport"] or ""), seo["viewport"])
            check("seo.h1", "h1에 2027년·정부 지원금 문구", "2027년" in seo["h1"] and "정부 지원금" in seo["h1"], seo["h1"])
            check("seo.faq_jsonld", "JSON-LD FAQPage 6문항 이상 + Question/Answer 구조 유효 + WebApplication",
                  seo["faqCount"] >= 6 and seo["faqValid"] and seo["appLd"], f"FAQ {seo['faqCount']}문항 · LD {seo['ldCount']}개")
            check("seo.faq_match", "화면 FAQ(details) 문항 수·질문이 JSON-LD와 일치",
                  seo["faqDetails"] == seo["faqCount"] and seo["faqSummaryTexts"] == seo["faqQuestions"],
                  f"화면 {seo['faqDetails']} / LD {seo['faqCount']}")
            check("content.disclaimer", "참고용 안내 문구가 요구 문구와 정확히 일치",
                  seo["disclaimer"] == "본 계산 결과는 최신 정부 공개 기준을 바탕으로 한 참고용 모의계산이며, 지자체별 추가 출산지원금이나 개별 고용보험 요건에 따라 실제 지급액과 다를 수 있습니다. 정확한 지급액은 복지로·고용24에서 확인하세요.",
                  seo["disclaimer"][:50] + "…")
            check("content.official_links", "공식 사이트 링크(복지로·고용24·정부24·아이사랑·국민행복카드) 존재",
                  all(any(h.startswith(u) for h in seo["officialLinks"]) for u in ["https://www.bokjiro.go.kr", "https://www.work24.go.kr", "https://www.gov.kr", "https://www.childcare.go.kr", "https://www.voucher.go.kr"]),
                  ", ".join(seo["officialLinks"]))
            check("content.sources", "출처 5건 + 기준일(2026.12.20)·보건복지부 2026.12.3 개편안·고용보험법 시행령 명시",
                  seo["sourceItems"] == 5 and "2026년 12월 20일" in seo["sourceText"] and "2026.12.3" in seo["sourceText"]
                  and "아이맞이지원금" in seo["sourceText"] and "제95조의3" in seo["sourceText"] and "기준일" in seo["footerText"],
                  f"출처 {seo['sourceItems']}건")
            check("slots.default_paidkit_active", "기본 설정에서 paidKit(AI 부수익 진단기) 배너 활성: 배지·제목·설명·CTA·링크(_blank/noopener) + 가격표 없음",
                  seo["slotKitHidden"] is False and seo["slotKitState"] == "active"
                  and seo["kitBadge"] == "육아 중 부수익 루트"
                  and seo["kitTitle"] == "육아하면서 하루 1시간, 나에게 맞는 AI 부수익 루트 찾기"
                  and seo["kitDesc"] == "얼굴·인스타 공개 없이 집에서 시작할 수 있는 AI 부업 유형을 6문항 1분 진단으로 확인해 보세요."
                  and seo["kitNote"] == "무료 · 회원가입 없음 · 답변은 브라우저에만 저장"
                  and seo["kitPrice"] == "" and seo["kitBullets"] == 0
                  and seo["kitHref"] == "https://koreansumilim.github.io/ai-income-finder/"
                  and seo["kitTarget"] == "_blank" and "noopener" in seo["kitRel"] and "sponsored" not in seo["kitRel"]
                  and seo["kitCta"] == "1분 무료 진단 해보기",
                  f"{seo['kitTitle']} · {seo['kitHref']}")
            check("slots.default_banners_stack", "진단기 배너가 쿠팡 파트너스 배너 위에 겹침 없이 위아래로 표시(같은 너비·분리 간격)",
                  seo["kitRect"] and seo["cpRect"] and seo["kitRect"]["bottom"] <= seo["cpRect"]["top"]
                  and seo["kitRect"]["x"] == seo["cpRect"]["x"] and seo["kitRect"]["w"] == seo["cpRect"]["w"]
                  and seo["kitRect"]["w"] == 1080 and seo["kitRect"]["h"] > 60 and seo["cpRect"]["h"] > 60,
                  f"kit={seo['kitRect']} cp={seo['cpRect']}")
            check("slots.default_coupang_active", "기본 설정에서 쿠팡 파트너스 배너 활성: 지정 제목·설명·배지·CTA·단축 링크(_blank/sponsored) + 공식 대가성 문구",
                  seo["slotCpHidden"] is False and seo["slotCpState"] == "active"
                  and seo["cpBadge"] == "쿠팡 파트너스"
                  and seo["cpTitle"] == "목욕 시간이 편해지는 육아템 · 아토팜 탑투토 워시"
                  and seo["cpDesc"] == "아토팜 탑투토 워시 460ml — 아기 목욕 시간에 부담 없는 순한 세정제"
                  and seo["cpHref"] == "https://link.coupang.com/a/jB7nvyfiEK"
                  and seo["cpTarget"] == "_blank" and "noopener" in seo["cpRel"] and "sponsored" in seo["cpRel"]
                  and seo["cpCta"] == "쿠팡에서 보기"
                  and seo["cpDisclosure"] == official_disclosure,
                  f"{seo['cpTitle']} · {seo['cpHref']}")
            check("slots.default_coupang_mid_active", "기본 설정에서 중간 쿠팡 팁 카드 활성(입력 폼 바로 아래 · 첫 로드부터 노출): 지정 문구·카드 전체 링크(_blank/sponsored) + 공식 대가성 문구 · 11px 조용한 고지",
                  seo["slotCmHidden"] is False and seo["slotCmState"] == "active"
                  and seo["cmTag"] == "A"
                  and seo["cmKicker"] == "💡 육아 준비물 같이 챙기기"
                  and seo["cmTitle"] == "출산·육아 준비물, 미리 챙겨 두면 덜 허둥대요"
                  and seo["cmDesc"] == "코멧 퓨어 라이트 아기물티슈 캡형 120매 10개 — 매일 몇 장씩 쓰는 소모품이라 미리 챙겨 두면 편해요."
                  and seo["cmHref"] == "https://link.coupang.com/a/jB68aTwTvw"
                  and seo["cmTarget"] == "_blank" and "noopener" in seo["cmRel"] and "sponsored" in seo["cmRel"]
                  and seo["cmCta"] == "물티슈 살펴보기 →"
                  and seo["cmPartner"] is True and seo["cmBadgeCount"] == 0
                  and seo["cmFootFont"] == "11px"
                  and seo["cmDisclosure"] == official_disclosure,
                  f"{seo['cmTitle']} · {seo['cmHref']}")
            check("slots.default_coupang_mid_position", "중간 쿠팡 팁 카드는 입력 폼 바로 아래(form-card bottom ≤ mid top ≤ +40px) · 같은 폭",
                  seo["formCardRect"] and seo["cmRect"]
                  and seo["cmRect"]["top"] >= seo["formCardRect"]["bottom"] - 1
                  and seo["cmRect"]["top"] - seo["formCardRect"]["bottom"] <= 40
                  and seo["cmRect"]["w"] == seo["formCardRect"]["w"],
                  f"form bottom={seo['formCardRect']['bottom'] if seo['formCardRect'] else None} / mid={seo['cmRect']}")

            # ---- 초기 화면/폼 기본값 ----
            init = page.evaluate(
                """() => {
                    const q = (s) => document.querySelector(s);
                    return {
                        totalWon: q('#result-total').getAttribute('data-won'),
                        totalText: q('#result-total').textContent,
                        lumpWon: q('#result-lump').getAttribute('data-won'),
                        monthlyWon: q('#result-monthly').getAttribute('data-won'),
                        leaveWon: q('#result-leave').getAttribute('data-won'),
                        basis: q('#result-basis-badge').textContent,
                        regime: q('#result-card').getAttribute('data-regime'),
                        totalLabel: q('#result-total-label').textContent,
                        chips: Array.from(document.querySelectorAll('#result-scenario .scenario-chip')).map(x => x.textContent),
                        itemRows: Array.from(document.querySelectorAll('#items-tbody tr')).map(tr => tr.getAttribute('data-key')),
                        itemAmounts: Array.from(document.querySelectorAll('#items-tbody tr td.amount-cell')).map(td => Number(td.getAttribute('data-won'))),
                        itemsTotalWon: Number(q('#items-total span').getAttribute('data-won')),
                        bandRows: Array.from(document.querySelectorAll('#bands-tbody tr')).map(tr => tr.getAttribute('data-key')),
                        bandAmounts: Array.from(document.querySelectorAll('#bands-tbody tr td.amount-cell')).map(td => Number(td.getAttribute('data-won'))),
                        leaveHidden: q('#leave-block').hidden,
                        dueOptions: Array.from(q('#due-month').options).map(o => o.value),
                        dueValue: q('#due-month').value,
                        ageOptions: q('#age-months').options.length,
                        ageWrapHidden: q('#age-wrap').hidden,
                        pendingWrapHidden: q('#pending-wrap').hidden,
                        regionOptions: Array.from(q('#region').options).map(o => o.value),
                        regionValue: q('#region').value,
                        singleHidden: q('#leave-single-fields').hidden,
                        bothHidden: q('#leave-both-fields').hidden,
                        notices: Array.from(document.querySelectorAll('#result-notices .notice-item')).map(n => n.textContent),
                        copyBtn: !!q('#copy-result'), linkBtn: !!q('#copy-link'),
                        cashText: q('#result-cash-text').textContent
                    };
                }"""
            )
            metrics["initial"] = init
            check("default.total", "기본 상태(2027.01 첫째·가정양육·기본지역) 총액 4,840만원·regime new",
                  init["totalWon"] == "48400000" and init["totalText"] == "4,840" and init["regime"] == "new"
                  and init["lumpWon"] == "10000000" and init["monthlyWon"] == "38400000" and init["leaveWon"] == "0",
                  f"{init['totalText']}만원 / {init['basis']}")
            check("default.labels", "총액 라벨·기준 배지·시나리오 칩(출생 예정·첫째·가정양육·기본지역)",
                  "만 13세까지" in init["totalLabel"] and "2027년 1월 1일 이후 출생" in init["basis"]
                  and init["chips"][0] == "2027년 1월 출생 예정" and "첫째" in init["chips"] and "가정양육" in init["chips"] and "기본지역" in init["chips"],
                  " / ".join(init["chips"]))
            check("default.items_table", "항목별 표: 아이맞이지원금·아동기본수당·가정보육 가산금 3행, 합계 4,840만원",
                  init["itemRows"] == ["matching", "childBasic", "homeBonus"] and init["itemAmounts"] == [10000000, 31200000, 7200000]
                  and init["itemsTotalWon"] == 48400000,
                  f"{init['itemRows']} · 합계 {init['itemsTotalWon']}")
            check("default.bands_table", "기간별 표: 0~1세 1,200만 + 2세~12세 2,640만",
                  init["bandRows"] == ["age01", "age2"] and init["bandAmounts"] == [12000000, 26400000],
                  f"{init['bandAmounts']}")
            check("default.cash_line", "현금 수령액 안내(3,280만원 · 상품권 1,560만원 포함)",
                  "3,280만원" in init["cashText"] and "1,560만원" in init["cashText"], init["cashText"])
            check("default.form_state", "폼 기본값: 출산 예정 월 13개 선택지(2026-12~2027-12), 월령 108개(0~107개월), 지역 2개(기본/우대)",
                  init["dueOptions"][0] == "2026-12" and init["dueOptions"][-1] == "2027-12" and len(init["dueOptions"]) == 13
                  and init["ageOptions"] == 108 and init["ageWrapHidden"] is True and init["pendingWrapHidden"] is True
                  and init["regionOptions"] == ["basic", "priority"] and init["regionValue"] == "basic"
                  and init["singleHidden"] is True and init["bothHidden"] is True and init["leaveHidden"] is True,
                  f"출생월 {len(init['dueOptions'])}개 · 월령 {init['ageOptions']}개")
            check("default.share_buttons", "결과 복사·결과 링크 복사 버튼 존재", init["copyBtn"] and init["linkBtn"], "존재")

            # ================================================================
            # B. 계산 로직 정확도 (원 단위 오차 0)
            # ================================================================
            cases = pure_cases()
            payload = [{"id": c["id"], "input": c["input"], "now": c["now"]} for c in cases]
            raw_results = page.evaluate(
                """(payload) => {
                    const out = {};
                    for (const c of payload) {
                        const r = window.BabyCalc.calculate(c.input, {now: c.now});
                        out[c.id] = {
                            regime: r.regime, region: r.region,
                            total: r.buckets.total, lump: r.buckets.lumpSum, monthly: r.buckets.monthly, leave: r.buckets.leave,
                            cash: r.cash.total, nonCash: r.cash.nonCash,
                            bands: r.bands.map(b => [b.key, b.months, b.monthly, b.amount]),
                            eligible66: r.leave.eligible66,
                            leaveEntries: r.leave.parents.map(p => p.entries.map(e => e.amount)),
                            leaveParentTotals: r.leave.parents.map(p => p.total),
                            notices: r.notices.map(n => n.text).join(' | ')
                        };
                    }
                    return out;
                }""",
                payload,
            )
            metrics["pure_cases"] = len(cases)
            failed_pure = []
            for c in cases:
                got = raw_results.get(c["id"], {})
                diffs = []
                for key, exp in c["expect"].items():
                    if key == "noticeIncludes":
                        for kw in exp:
                            if kw not in got.get("notices", ""):
                                diffs.append(f"notice missing '{kw}'")
                    elif key == "noticeExcludes":
                        for kw in exp:
                            if kw in got.get("notices", ""):
                                diffs.append(f"notice should not include '{kw}'")
                    elif key == "leaveEntries":
                        if got.get("leaveEntries") != exp:
                            diffs.append(f"leaveEntries {got.get('leaveEntries')} != {exp}")
                    else:
                        if got.get(key) != exp:
                            diffs.append(f"{key} {got.get(key)} != {exp}")
                if diffs:
                    failed_pure.append(f"{c['id']}: {'; '.join(diffs)}")
                check(f"calc.{c['id']}", c["name"], not diffs, "오차 0원" if not diffs else " | ".join(diffs))
            metrics["pure_failed"] = failed_pure

            # 합계 검산: 모든 케이스에서 버킷 합 = 총액, 밴드 합 = 월 지원금
            consistency = page.evaluate(
                """(payload) => {
                    const bad = [];
                    for (const c of payload) {
                        const r = window.BabyCalc.calculate(c.input, {now: c.now});
                        const bsum = r.buckets.lumpSum + r.buckets.monthly + r.buckets.leave;
                        const bandSum = r.bands.reduce((s,b)=>s+b.amount, 0);
                        const rowSum = r.rows.reduce((s,x)=>s+x.amount, 0);
                        if (bsum !== r.buckets.total) bad.push(c.id + ' bucket');
                        if (bandSum !== r.buckets.monthly) bad.push(c.id + ' band ' + bandSum + ' vs ' + r.buckets.monthly);
                        if (rowSum !== r.buckets.total) bad.push(c.id + ' rows');
                        if (r.cash.total + r.cash.nonCash !== r.buckets.total) bad.push(c.id + ' cash');
                    }
                    return bad;
                }""",
                payload,
            )
            check("calc.consistency", "전 케이스 회계 검산: 버킷 합=총액, 기간별 합=월 지원금, 항목별 합=총액, 현금+비현금=총액",
                  len(consistency) == 0, ", ".join(consistency[:5]) or f"{len(cases)}건 모두 일치")

            # 제도 판별 함수
            regime_checks = page.evaluate(
                """() => ({
                    newDue2027: window.BabyCalc.regimeOf({status:'prenatal', dueMonth:'2027-01'}, new Date('2026-12-20T12:00:00+09:00')),
                    oldDue2026: window.BabyCalc.regimeOf({status:'prenatal', dueMonth:'2026-12'}, new Date('2026-12-20T12:00:00+09:00')),
                    bornNow0: window.BabyCalc.regimeOf({status:'born', ageMonths:0}, new Date('2026-12-20T12:00:00+09:00')),
                    born2027: window.BabyCalc.regimeOf({status:'born', ageMonths:3}, new Date('2027-04-10T12:00:00+09:00'))
                })"""
            )
            check("calc.regime", "제도 판별: 2027-01 이후 출생=개편 / 2026-12 이하·현재 출생아=현행 / 2027년생 3개월=개편",
                  regime_checks == {"newDue2027": "new", "oldDue2026": "current", "bornNow0": "current", "born2027": "new"},
                  json.dumps(regime_checks, ensure_ascii=False))

            # 공유 텍스트 빌더
            share_text = page.evaluate(
                """() => {
                    const r = window.BabyCalc.calculate({order:'second', status:'prenatal', dueMonth:'2027-01', region:'basic', care:'home', leave:'single', wage:4000000, months:6}, {now:'2026-12-20'});
                    return window.BabyCalc.buildShareText(r, 'https://example.com/baby/?order=second');
                }"""
            )
            check("share.text_builder", "공유 텍스트: 총액·버킷·기간별·육아휴직·기준일·링크·해시태그 포함",
                  all(k in share_text for k in ["6,390만원", "아이맞이지원금", "1,200만원", "아동기본수당", "3,840만원", "육아휴직", "1,350만원", "2026-12-20", "https://example.com/baby/?order=second", "#육아지원금", "#출산지원금"]),
                  share_text.split("\n")[0] + " … " + str(len(share_text)) + "자")

            # ================================================================
            # C. DOM 입력 → 결과 반영 E2E
            # ================================================================
            # C1. 2026-12 둘째 · 어린이집 → 3,660만원
            page.select_option("#due-month", "2026-12")
            radio(page, "order", "second")
            radio(page, "care", "daycare")
            wait_total(page, 36600000)
            c1 = page.evaluate(
                """() => ({
                    total: document.querySelector('#result-total').getAttribute('data-won'),
                    regime: document.querySelector('#result-card').getAttribute('data-regime'),
                    regionOptions: Array.from(document.querySelector('#region').options).map(o => o.value),
                    basis: document.querySelector('#result-basis-badge').textContent,
                    itemsText: document.querySelector('#items-tbody').innerText.replace(/\\s+/g, ' '),
                    notices: document.querySelector('#result-notices').innerText.replace(/\\s+/g, ' '),
                    cash: document.querySelector('#result-cash-text').textContent,
                    lump: document.querySelector('#result-lump').getAttribute('data-won'),
                    monthly: document.querySelector('#result-monthly').getAttribute('data-won')
                })"""
            )
            check("dom.old.daycare", "DOM: 2026-12 둘째·어린이집 → 3,660만원 · 현행 배지 · 지역 선택지 4개",
                  c1["total"] == "36600000" and c1["regime"] == "current" and c1["regionOptions"] == ["metro", "nonmetro", "disadv_u", "disadv_s"]
                  and "2026년 12월 31일 이전 출생" in c1["basis"] and c1["lump"] == "3000000" and c1["monthly"] == "33600000",
                  f"{c1['total']} / {c1['regionOptions']}")
            check("dom.old.daycare_notes", "DOM: 어린이집 차감 구조(0세 보육료 58.4·현금 41.6 / 1세 보육료 51.5·현금 0) 표시",
                  "58.4만원" in c1["itemsText"] and "41.6만원" in c1["itemsText"] and "51.5만원" in c1["itemsText"]
                  and "현금 차액 없음" in c1["itemsText"] and "2,059.2만원" in c1["cash"] and "1,600.8만원" in c1["cash"],
                  c1["cash"])
            check("dom.old.daycare_notice", "DOM: 어린이집 이용 안내 문구 노출", "보육료 차감 후 차액만 현금 지급" in c1["notices"], c1["notices"][:60])

            # C2. 2027-01 첫째 · 가정양육 복귀 → 4,840만원
            page.select_option("#due-month", "2027-01")
            radio(page, "order", "first")
            radio(page, "care", "home")
            wait_total(page, 48400000)
            c2 = page.evaluate(
                """() => ({
                    total: document.querySelector('#result-total').getAttribute('data-won'),
                    regionOptions: Array.from(document.querySelector('#region').options).map(o => o.value),
                    regionValue: document.querySelector('#region').value,
                    dueOptions: Array.from(document.querySelector('#due-month').options).map(o => o.value)
                })"""
            )
            check("dom.back_to_new", "DOM: 2027-01 복귀 → 4,840만원, 지역 선택지 2개(기본/우대)로 전환",
                  c2["total"] == "48400000" and c2["regionOptions"] == ["basic", "priority"] and c2["regionValue"] == "basic",
                  f"{c2['total']} / {c2['regionOptions']}")

            # C3. 2027-03 출생(1~6월) → 차액 정산 안내
            page.select_option("#due-month", "2027-03")
            wait_total(page, 48400000)
            c3 = page.evaluate("() => document.querySelector('#result-notices').innerText.replace(/\\s+/g, ' ')")
            check("dom.jan_jun_notice", "DOM: 2027.03 출생 → 1~6월 출생아 7월 차액 정산 안내 노출",
                  "2027년 1~6월" in c3 and "차액" in c3, c3[:90])
            page.select_option("#due-month", "2027-01")

            # C4. 육아휴직 1명: 통상임금 300만 · 12개월 → 2,310만원
            radio(page, "leave", "single")
            page.fill("#wage", "3000000")
            page.select_option("#leave-months", "12")
            wait_total(page, 71500000)
            c4 = page.evaluate(
                """() => {
                    const rows = Array.from(document.querySelectorAll('#leave-tbody tr'));
                    return {
                        showSingle: !document.querySelector('#leave-single-fields').hidden,
                        showBoth: !document.querySelector('#leave-both-fields').hidden,
                        leaveWon: document.querySelector('#result-leave').getAttribute('data-won'),
                        leaveSub: document.querySelector('#result-leave-sub').textContent,
                        leaveHidden: document.querySelector('#leave-block').hidden,
                        rowCount: rows.length,
                        m1: rows[0].querySelector('td').getAttribute('data-won'),
                        m4: rows[3].querySelector('td').getAttribute('data-won'),
                        m7: rows[6].querySelector('td').getAttribute('data-won'),
                        m12: rows[11].querySelector('td').getAttribute('data-won'),
                        firstBasis: rows[0].querySelectorAll('td')[1].textContent,
                        seventhBasis: rows[6].querySelectorAll('td')[1].textContent,
                        foot: document.querySelector('#leave-tfoot').innerText.replace(/\\s+/g, ' ')
                    };
                }"""
            )
            check("dom.leave_single", "DOM: 육아휴직 1명(300만·12개월) → 2,310만원, 필드 전환, 월별 표 12행",
                  c4["showSingle"] and not c4["showBoth"] and c4["leaveWon"] == "23100000" and not c4["leaveHidden"]
                  and c4["rowCount"] == 12 and c4["m1"] == "2500000" and c4["m4"] == "2000000" and c4["m7"] == "1600000" and c4["m12"] == "1600000",
                  f"1월 {c4['m1']} / 4월 {c4['m4']} / 7월 {c4['m7']} / 합계 {c4['foot']}")
            check("dom.leave_single_basis", "DOM: 육아휴직 월별 표 적용 기준(통상임금 100%/80%·상한) 표시",
                  "통상임금 100% · 상한 250만원" in c4["firstBasis"] and "통상임금 80% · 상한 160만원" in c4["seventhBasis"],
                  f"{c4['firstBasis']} / {c4['seventhBasis']}")

            # C5. 빠른 선택 칩(250만) → 6개월 = 1,350만원
            page.click('.chip[data-wage="3000000"]')
            page.select_option("#leave-months", "6")
            wait_total(page, 61900000)
            c5 = page.evaluate("() => ({wage: document.querySelector('#wage').value, leave: document.querySelector('#result-leave').getAttribute('data-won')})")
            check("dom.wage_chip", "DOM: 통상임금 빠른 선택 칩·6개월 → 육아휴직 1,350만원",
                  c5["wage"] == "3000000" and c5["leave"] == "13500000", c5)

            # C6. 6+6: 부모 각 500만·6개월 → 4,000만원
            radio(page, "leave", "both66")
            page.fill("#wage-a", "5000000")
            page.select_option("#months-a", "6")
            page.fill("#wage-b", "5000000")
            page.select_option("#months-b", "6")
            wait_total(page, 88400000)
            c6 = page.evaluate(
                """() => {
                    const rows = Array.from(document.querySelectorAll('#leave-tbody tr'));
                    const cell = (r, i) => rows[r].querySelectorAll('td')[i].getAttribute('data-won');
                    return {
                        showSingle: !document.querySelector('#leave-single-fields').hidden,
                        showBoth: !document.querySelector('#leave-both-fields').hidden,
                        leaveWon: document.querySelector('#result-leave').getAttribute('data-won'),
                        leaveSub: document.querySelector('#result-leave-sub').textContent,
                        rowCount: rows.length,
                        m1a: cell(0, 0), m3a: cell(2, 0), m6a: cell(5, 0),
                        m6b: cell(5, 1), m6sum: cell(5, 2),
                        memo6: rows[5].querySelectorAll('td')[3].textContent,
                        foot: document.querySelector('#leave-tfoot').innerText.replace(/\\s+/g, ' '),
                        thead: document.querySelector('#leave-thead').innerText.replace(/\\s+/g, ' ')
                    };
                }"""
            )
            check("dom.leave_66", "DOM: 6+6(부모 각 500만·6개월) → 4,000만원, 월별 표 6행, 6개월차 450만원 적용",
                  c6["showBoth"] and not c6["showSingle"] and c6["leaveWon"] == "40000000" and c6["rowCount"] == 6
                  and c6["m1a"] == "2500000" and c6["m3a"] == "3000000" and c6["m6a"] == "4500000" and c6["m6b"] == "4500000"
                  and c6["m6sum"] == "9000000" and "6+6 상한 450만" in c6["memo6"] and "부" in c6["thead"] and "모" in c6["thead"]
                  and "6+6 특례(공통 6개월)" in c6["foot"] and "4,000만원" in c6["foot"],
                  f"{c6['leaveSub']} / {c6['foot']}")
            check("dom.result_leave_total", "DOM: 6+6 결과 총액 = 4,840 + 4,000 = 8,840만원", c6["leaveWon"] == "40000000", "OK")

            # C7. 6+6 비대칭(부 6개월·모 3개월) → 2,200만원 + 공통 3개월 안내
            page.select_option("#months-b", "3")
            wait_total(page, 70400000)
            c7 = page.evaluate("() => ({leave: document.querySelector('#result-leave').getAttribute('data-won'), notices: document.querySelector('#result-notices').innerText.replace(/\\s+/g, ' ')})")
            check("dom.leave_66_uneven", "DOM: 6+6 비대칭(부 6·모 3개월) → 2,200만원 + 공통 3개월 특례 안내",
                  c7["leave"] == "22000000" and "공통으로 사용한 3개월" in c7["notices"], c7["leave"])

            # C8. 초기화 → 기본값 복귀
            page.click("#calc-reset")
            wait_total(page, 48400000)
            c8 = page.evaluate(
                """() => ({
                    total: document.querySelector('#result-total').getAttribute('data-won'),
                    due: document.querySelector('#due-month').value,
                    order: document.querySelector('input[name="order"]:checked').value,
                    care: document.querySelector('input[name="care"]:checked').value,
                    leave: document.querySelector('input[name="leave"]:checked').value,
                    singleHidden: document.querySelector('#leave-single-fields').hidden,
                    regionValue: document.querySelector('#region').value,
                    toast: document.querySelector('#toast').textContent
                })"""
            )
            check("dom.reset", "DOM: 초기화 → 기본 조건(2027-01·첫째·가정양육·휴직 없음·기본지역) 4,840만원 복귀",
                  c8["total"] == "48400000" and c8["due"] == "2027-01" and c8["order"] == "first" and c8["care"] == "home"
                  and c8["leave"] == "none" and c8["singleHidden"] and c8["regionValue"] == "basic" and "되돌렸어요" in c8["toast"],
                  f"{c8['total']} / {c8['due']}")

            # C9. 이미 태어났어요(0개월) → 현행 제도, 첫만남 미수령 체크
            radio(page, "status", "born")
            page.wait_for_function("() => document.querySelector('#result-card').getAttribute('data-regime') === 'current'")
            wait_total(page, 33600000)
            c9 = page.evaluate(
                """() => ({
                    total: document.querySelector('#result-total').getAttribute('data-won'),
                    totalLabel: document.querySelector('#result-total-label').textContent,
                    ageWrapHidden: document.querySelector('#age-wrap').hidden,
                    dueWrapHidden: document.querySelector('#due-wrap').hidden,
                    pendingHidden: document.querySelector('#pending-wrap').hidden,
                    ageOptions: document.querySelector('#age-months').options.length,
                    regionOptions: Array.from(document.querySelector('#region').options).map(o => o.value),
                    scenario: Array.from(document.querySelectorAll('#result-scenario .scenario-chip')).map(x => x.textContent)
                })"""
            )
            check("dom.born", "DOM: 태어났어요·0개월 → 현행 제도 3,360만원(일시금 제외), 월령/체크박스 표시",
                  c9["total"] == "33600000" and "지금부터" in c9["totalLabel"] and not c9["ageWrapHidden"] and c9["dueWrapHidden"]
                  and not c9["pendingHidden"] and c9["ageOptions"] == 108 and c9["regionOptions"] == ["metro", "nonmetro", "disadv_u", "disadv_s"],
                  f"{c9['total']} / {c9['scenario']}")
            page.check("#voucher-pending")
            wait_total(page, 35600000)
            c9b = page.evaluate("() => ({total: document.querySelector('#result-total').getAttribute('data-won'), lump: document.querySelector('#result-lump').getAttribute('data-won')})")
            check("dom.born.pending", "DOM: 첫만남이용권 미수령 체크 → 200만원 추가(3,560만원)",
                  c9b["total"] == "35600000" and c9b["lump"] == "2000000", c9b)

            # 12개월 선택 → 2,040만 + 체크 유지 200만 = 2,240만
            page.select_option("#age-months", "12")
            wait_total(page, 22400000)
            c9c = page.evaluate("() => ({total: document.querySelector('#result-total').getAttribute('data-won'), monthly: document.querySelector('#result-monthly').getAttribute('data-won')})")
            check("dom.born.12m", "DOM: 현재 12개월 + 첫만남 체크 → 2,240만원 (부모급여 600 + 아동수당 1,440 + 200)",
                  c9c["total"] == "22400000" and c9c["monthly"] == "20400000", c9c)

            # 20개월 + 6+6 선택 → 요건 미충족 안내, 일반 기준 2,700만원
            page.select_option("#age-months", "20")
            page.uncheck("#voucher-pending")
            radio(page, "leave", "both66")
            wait_total(page, 27000000 + 15600000)  # 부모급여 1세 4개월 200만 + 아동수당 136개월 1,360만 + 휴직 2,700만 = 4,260만
            c9d = page.evaluate("() => ({leave: document.querySelector('#result-leave').getAttribute('data-won'), notices: document.querySelector('#result-notices').innerText.replace(/\\s+/g, ' ')})")
            check("dom.66_ineligible", "DOM: 생후 20개월 + 6+6 → 요건 미충족 안내 후 일반 기준 2,700만원",
                  c9d["leave"] == "27000000" and "18개월" in c9d["notices"], c9d["leave"])

            # ================================================================
            # D. 공유 기능
            # ================================================================
            page.click("#calc-reset")
            wait_total(page, 48400000)
            page.click("#copy-result")
            page.wait_for_timeout(200)
            copied = page.evaluate("() => navigator.clipboard.readText()")
            toast1 = page.evaluate("() => ({hidden: document.querySelector('#toast').hidden, text: document.querySelector('#toast').textContent})")
            check("share.copy_result", "결과 복사: 클립보드에 총액·버킷·기간별·해시태그·링크 포함 + 토스트 노출",
                  "4,840만원" in copied and "아이맞이지원금" in copied and "1,000만원" in copied and "3,840만원" in copied
                  and "1,200만원" in copied and "2,640만원" in copied and "#육아지원금" in copied
                  and ("내 조건으로 계산하기: " + DEPLOY_URL + "?") in copied and "?order=first" in copied and not toast1["hidden"] and "복사했어요" in toast1["text"],
                  f"{len(copied)}자 · {copied.splitlines()[0]}")
            metrics["copied_text"] = copied

            # 공유 링크: 결과 링크 복사 → 새 페이지에서 같은 조건 복원
            page.select_option("#due-month", "2026-12")
            radio(page, "order", "second")
            radio(page, "care", "daycare")
            radio(page, "leave", "single")
            page.fill("#wage", "3000000")
            page.select_option("#leave-months", "12")
            wait_total(page, 36600000 + 23100000)
            page.click("#copy-link")
            page.wait_for_timeout(200)
            shared_url = page.evaluate("() => navigator.clipboard.readText()").strip()
            check("share.copy_link", "결과 링크 복사: 현재 조건이 쿼리로 담긴 절대 URL 복사",
                  shared_url.startswith(DEPLOY_URL + "?") and "due=2026-12" in shared_url and "order=second" in shared_url
                  and "care=daycare" in shared_url and "leave=single" in shared_url and "wage=3000000" in shared_url and "months=12" in shared_url,
                  shared_url)
            page2 = ctx_d.new_page()
            tracker.attach(page2, "share-restore")
            # 로컬 검증 중에는 같은 쿼리스트링을 로컬 서버 주소로 열어 복원 동작을 확인
            local_shared_url = base_url + "?" + shared_url.split("?", 1)[1] if "?" in shared_url else shared_url
            page2.goto(local_shared_url, wait_until="networkidle")
            wait_total(page2, 59700000)
            restored = page2.evaluate(
                """() => ({
                    total: document.querySelector('#result-total').getAttribute('data-won'),
                    due: document.querySelector('#due-month').value,
                    order: document.querySelector('input[name="order"]:checked').value,
                    care: document.querySelector('input[name="care"]:checked').value,
                    leave: document.querySelector('input[name="leave"]:checked').value,
                    wage: document.querySelector('#wage').value,
                    months: document.querySelector('#leave-months').value,
                    region: document.querySelector('#region').value,
                    regime: document.querySelector('#result-card').getAttribute('data-regime')
                })"""
            )
            check("share.link_restore", "공유 링크 재진입: 입력값과 결과(5,970만원) 완전 복원",
                  restored["total"] == "59700000" and restored["due"] == "2026-12" and restored["order"] == "second"
                  and restored["care"] == "daycare" and restored["leave"] == "single" and restored["wage"] == "3000000"
                  and restored["months"] == "12" and restored["region"] == "metro" and restored["regime"] == "current",
                  json.dumps(restored, ensure_ascii=False))
            page2.close()

            # FAQ 토글
            page.click("#calc-reset")
            wait_total(page, 48400000)
            faq_toggle = page.evaluate(
                """() => {
                    const items = Array.from(document.querySelectorAll('.faq-item'));
                    const second = items[1];
                    const before = second.open;
                    second.querySelector('summary').click();
                    const after = second.open;
                    return {before, after, firstOpen: items[0].open};
                }"""
            )
            check("faq.toggle", "FAQ 아코디언 토글 동작(클릭 시 열림)", faq_toggle["before"] is False and faq_toggle["after"] is True, faq_toggle)

            # ================================================================
            # E. 레이아웃(데스크톱 1280) + 스크린샷
            # ================================================================
            page.evaluate("() => window.scrollTo(0, 0)")
            hide_toast(page)
            page.wait_for_timeout(120)
            ov_d = overflow_info(page)
            metrics["overflow_desktop_initial"] = ov_d
            check("layout.desktop_initial", "데스크톱 1280px 초기: 가로 스크롤 0",
                  ov_d["docScrollWidth"] <= ov_d["innerWidth"] and ov_d["bodyScrollWidth"] <= ov_d["innerWidth"] and not ov_d["offenders"],
                  f"scrollWidth {ov_d['docScrollWidth']} / {ov_d['innerWidth']}")
            page.screenshot(path=os.path.join(PREVIEWS, "landing.png"))

            # 대표 결과 케이스: 둘째 · 2027.01 출생 예정 · 가정양육 · 기본지역 · 부모 중 1명 6개월(통상임금 400만)
            radio(page, "status", "prenatal")
            page.select_option("#due-month", "2027-01")
            radio(page, "order", "second")
            radio(page, "care", "home")
            radio(page, "leave", "single")
            page.fill("#wage", "4000000")
            page.select_option("#leave-months", "6")
            wait_total(page, 63900000)
            ov_d2 = overflow_info(page)
            check("layout.desktop_result", "데스크톱 1280px 결과 화면: 가로 스크롤 0 · 총 6,390만원",
                  ov_d2["docScrollWidth"] <= ov_d2["innerWidth"] and not ov_d2["offenders"],
                  f"scrollWidth {ov_d2['docScrollWidth']} / {ov_d2['innerWidth']} · total 6,390")
            page.evaluate("() => document.querySelector('#result').scrollIntoView({block: 'start'})")
            page.wait_for_timeout(150)
            page.screenshot(path=os.path.join(PREVIEWS, "result.png"))
            # 결과 카드 전체 캡처 (고정 헤더를 잠시 해제해 가림 없이 캡처)
            static_header(page, True)
            page.locator("#result-card").screenshot(path=os.path.join(PREVIEWS, "result_full.png"))
            static_header(page, False)

            # 6+6 결과도 한 컷 (보고용 추가)
            radio(page, "leave", "both66")
            page.fill("#wage-a", "5000000")
            page.fill("#wage-b", "4000000")
            page.select_option("#months-a", "12")
            page.select_option("#months-b", "12")
            wait_total(page, 1200 * 10000 + 3840 * 10000 + 5870 * 10000)  # 1,200 + 3,840 + 5,870 = 10,910만원
            page.evaluate("() => document.querySelector('#result').scrollIntoView({block: 'start'})")
            page.wait_for_timeout(120)
            static_header(page, True)
            page.locator("#result-card").screenshot(path=os.path.join(PREVIEWS, "result_66_full.png"))
            static_header(page, False)

            # 기본 설정(진단기 배너 + 쿠팡 파트너스 배너) 하단 캡처
            page.evaluate("() => window.scrollTo(0, document.documentElement.scrollHeight)")
            hide_toast(page)
            page.wait_for_timeout(150)
            page.screenshot(path=os.path.join(PREVIEWS, "slots_default.png"))

            # ================================================================
            # F. config.js 슬롯 활성화 테스트 (paidKit · coupangBanner)
            # ================================================================
            kit_js = """
            window.BABY_CALC_CONFIG = {
              siteName: '2027 육아·출산 지원금 계산기',
              siteUrl: 'https://example.github.io/baby-benefit-calc/',
              paidKit: { enabled: true, badge: '유료 템플릿', title: '육아 지원금·예방접종·가계부 올인원 시트', description: '테스트 설명', bullets: ['월별 지원금 입금 체크','예방접종·검진 일정'], priceLabel: '9,900원', priceNote: '출시 기념가', ctaLabel: '올인원 시트 미리보기', url: 'https://example.com/kit', note: '결제는 판매 페이지에서' },
              coupangBanner: { enabled: true, badge: '쿠팡 파트너스', title: '출산·육아 필수템 모아보기', description: '테스트 배너 설명', imageUrl: '', ctaLabel: '쿠팡에서 보기', url: 'https://link.coupang.com/example', disclosure: '이 포스팅은 쿠팡 파트너스 활동의 일환으로, 이에 따른 일정액의 수수료를 제공받습니다.' }
            };
            """
            ctx_cfg = browser.new_context(viewport={"width": 1280, "height": 900}, device_scale_factor=1)
            ctx_cfg.add_init_script(NO_SMOOTH_SCROLL)
            ctx_cfg.route("**/config.js", lambda route: route.fulfill(status=200, content_type="application/javascript; charset=utf-8", body=kit_js))
            page_cfg = ctx_cfg.new_page()
            tracker.attach(page_cfg, "config-active")
            page_cfg.goto(base_url, wait_until="networkidle")
            cfg = page_cfg.evaluate(
                """() => {
                    const kit = document.querySelector('#paid-kit-slot');
                    const cp = document.querySelector('#coupang-banner-slot');
                    const a = document.querySelector('#paid-kit-cta');
                    const b = document.querySelector('#coupang-cta');
                    return {
                        kitHidden: kit.hidden, kitState: kit.getAttribute('data-slot-state'),
                        kitTitle: document.querySelector('.promo-kit .promo-title') ? document.querySelector('.promo-kit .promo-title').textContent : '',
                        kitPrice: document.querySelector('.promo-kit .promo-price') ? document.querySelector('.promo-kit .promo-price').textContent : '',
                        kitBullets: document.querySelectorAll('.promo-kit .promo-bullets li').length,
                        kitHref: a ? a.getAttribute('href') : '', kitTarget: a ? a.getAttribute('target') : '', kitRel: a ? a.getAttribute('rel') : '', kitText: a ? a.textContent : '',
                        cpHidden: cp.hidden, cpState: cp.getAttribute('data-slot-state'),
                        cpTitle: document.querySelector('.promo-coupang .promo-title') ? document.querySelector('.promo-coupang .promo-title').textContent : '',
                        cpHref: b ? b.getAttribute('href') : '', cpTarget: b ? b.getAttribute('target') : '', cpRel: b ? b.getAttribute('rel') : '',
                        cpDisclosure: document.querySelector('#coupang-disclosure') ? document.querySelector('#coupang-disclosure').textContent : '',
                        cmHidden: document.querySelector('#coupang-mid-slot').hidden,
                        canonical: document.querySelector('link[rel="canonical"]').getAttribute('href'),
                        ogUrl: document.querySelector('meta[property="og:url"]').getAttribute('content'),
                        ogImage: document.querySelector('meta[property="og:image"]').getAttribute('content'),
                        appLdUrl: JSON.parse(Array.from(document.querySelectorAll('script[type="application/ld+json"]')).find(s => JSON.parse(s.textContent)['@type'] === 'WebApplication').textContent).url,
                        overflow: document.documentElement.scrollWidth + '/' + window.innerWidth
                    };
                }"""
            )
            metrics["config_active"] = cfg
            check("slots.paidKit_active", "config.js paidKit 활성화 시 판매 카드 노출(제목·가격·혜택·CTA·새 창 링크)",
                  not cfg["kitHidden"] and cfg["kitState"] == "active" and cfg["kitTitle"] == "육아 지원금·예방접종·가계부 올인원 시트"
                  and cfg["kitPrice"] == "9,900원" and cfg["kitBullets"] == 2 and cfg["kitHref"] == "https://example.com/kit"
                  and cfg["kitTarget"] == "_blank" and "noopener" in cfg["kitRel"] and "sponsored" in cfg["kitRel"] and cfg["kitText"] == "올인원 시트 미리보기",
                  f"{cfg['kitTitle']} · {cfg['kitPrice']}")
            check("slots.coupang_active", "config.js coupangBanner 활성화 시 배너 + 파트너스 고지 문구 + sponsored 링크 노출",
                  not cfg["cpHidden"] and cfg["cpState"] == "active" and cfg["cpTitle"] == "출산·육아 필수템 모아보기"
                  and cfg["cpHref"] == "https://link.coupang.com/example" and cfg["cpTarget"] == "_blank" and "sponsored" in cfg["cpRel"]
                  and cfg["cpDisclosure"] == "이 포스팅은 쿠팡 파트너스 활동의 일환으로, 이에 따른 일정액의 수수료를 제공받습니다.",
                  cfg["cpDisclosure"][:40] + "…")
            check("slots.custom_config_mid_off", "coupangMidBanner 미설정 시 중간 슬롯은 숨겨짐", cfg["cmHidden"] is True, f"hidden={cfg['cmHidden']}")
            check("config.siteUrl_meta", "siteUrl 설정 시 canonical·og:url·og:image·JSON-LD url 절대 주소로 반영",
                  cfg["canonical"] == "https://example.github.io/baby-benefit-calc/" and cfg["ogUrl"] == "https://example.github.io/baby-benefit-calc/"
                  and cfg["ogImage"] == "https://example.github.io/baby-benefit-calc/previews/og.png" and cfg["appLdUrl"] == "https://example.github.io/baby-benefit-calc/",
                  cfg["ogImage"])
            check("slots.active_overflow", "슬롯 활성화 상태에서도 데스크톱 가로 스크롤 0", cfg["overflow"] == "1280/1280", cfg["overflow"])
            page_cfg.evaluate("() => document.querySelector('#coupang-banner-slot').scrollIntoView({block: 'center'})")
            hide_toast(page_cfg)
            page_cfg.wait_for_timeout(100)
            page_cfg.screenshot(path=os.path.join(PREVIEWS, "slots_active.png"))
            ctx_cfg.close()

            # ================================================================
            # G. 모바일 390px
            # ================================================================
            ctx_m = browser.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2, is_mobile=True, has_touch=True)
            ctx_m.add_init_script(NO_SMOOTH_SCROLL)
            ctx_m.grant_permissions(["clipboard-read", "clipboard-write"], origin=base_origin)
            pm = ctx_m.new_page()
            tracker.attach(pm, "mobile")
            pm.goto(base_url, wait_until="networkidle")
            wait_total(pm, 48400000)
            ov_m0 = overflow_info(pm)
            metrics["overflow_mobile_initial"] = ov_m0
            check("layout.mobile_initial", "모바일 390px 초기: 가로 스크롤 0 · 총 4,840만원",
                  ov_m0["docScrollWidth"] <= ov_m0["innerWidth"] and ov_m0["bodyScrollWidth"] <= ov_m0["innerWidth"] and not ov_m0["offenders"],
                  f"scrollWidth {ov_m0['docScrollWidth']} / {ov_m0['innerWidth']} · offenders {ov_m0['offenders']}")
            hide_toast(pm)
            pm.evaluate("() => window.scrollTo(0, 0)")
            pm.wait_for_timeout(100)
            pm.screenshot(path=os.path.join(PREVIEWS, "mobile_landing.png"))

            # 모바일에서 대표 케이스 입력(둘째·2027.01·가정양육·기본지역·부모 중 1명 6개월·400만)
            radio(pm, "order", "second")
            radio(pm, "leave", "single")
            pm.fill("#wage", "4000000")
            pm.select_option("#leave-months", "6")
            wait_total(pm, 63900000)
            ov_m1 = overflow_info(pm)
            check("layout.mobile_result", "모바일 390px 결과 화면: 가로 스크롤 0 · 총 6,390만원",
                  ov_m1["docScrollWidth"] <= ov_m1["innerWidth"] and not ov_m1["offenders"],
                  f"scrollWidth {ov_m1['docScrollWidth']} / {ov_m1['innerWidth']} · offenders {ov_m1['offenders']}")
            hide_toast(pm)
            pm.evaluate("() => document.querySelector('#result').scrollIntoView({block: 'start'})")
            pm.wait_for_timeout(150)
            pm.screenshot(path=os.path.join(PREVIEWS, "mobile.png"))

            # 모바일 6+6 화면도 검증 + 가로 스크롤 0
            radio(pm, "leave", "both66")
            pm.fill("#wage-a", "5000000")
            pm.fill("#wage-b", "4000000")
            pm.select_option("#months-a", "12")
            pm.select_option("#months-b", "12")
            wait_total(pm, 109100000)
            ov_m2 = overflow_info(pm)
            check("layout.mobile_66", "모바일 390px 6+6 결과(10,910만원): 가로 스크롤 0",
                  ov_m2["docScrollWidth"] <= ov_m2["innerWidth"] and not ov_m2["offenders"],
                  f"scrollWidth {ov_m2['docScrollWidth']} / {ov_m2['innerWidth']} · offenders {ov_m2['offenders']}")

            # 모바일 표가 카드형으로 쌓였는지(thead 숨김) 확인
            mobile_table = pm.evaluate(
                """() => {
                    const thead = document.querySelector('#items-table thead');
                    const tr = document.querySelector('#items-tbody tr');
                    return { theadDisplay: getComputedStyle(thead).display, trDisplay: getComputedStyle(tr).display,
                             touchTargets: Array.from(document.querySelectorAll('.seg-face')).map(x => Math.round(x.getBoundingClientRect().height)) };
                }"""
            )
            check("layout.mobile_tables", "모바일 표는 카드형으로 쌓임(헤더 숨김·행 block) · 선택 버튼 높이 44px 이상",
                  mobile_table["theadDisplay"] == "none" and mobile_table["trDisplay"] == "block" and min(mobile_table["touchTargets"]) >= 44,
                  f"thead={mobile_table['theadDisplay']} tr={mobile_table['trDisplay']} seg={min(mobile_table['touchTargets'])}px")

            hide_toast(pm)
            pm.evaluate("() => window.scrollTo(0, 0)")
            pm.wait_for_timeout(100)
            pm.screenshot(path=os.path.join(PREVIEWS, "mobile_full.png"), full_page=True)
            mob_banners = pm.evaluate(
                """() => {
                    const k = document.querySelector('.promo-kit'); const c = document.querySelector('.promo-coupang');
                    if (!k || !c) return null;
                    const kr = k.getBoundingClientRect(); const cr = c.getBoundingClientRect();
                    return { kitBottom: Math.round(kr.bottom), kitW: Math.round(kr.width), kitH: Math.round(kr.height),
                             cpTop: Math.round(cr.top), cpW: Math.round(cr.width),
                             kitHref: document.querySelector('#paid-kit-cta').getAttribute('href'),
                             cpHref: document.querySelector('#coupang-cta').getAttribute('href') };
                }"""
            )
            check("slots.mobile_stack", "모바일 390px: 진단기 배너·쿠팡 배너가 겹침 없이 위아래로 쌓이고 링크 유지",
                  mob_banners and mob_banners["kitBottom"] <= mob_banners["cpTop"] and mob_banners["kitW"] == mob_banners["cpW"]
                  and mob_banners["kitW"] == 360 and mob_banners["kitH"] > 100
                  and mob_banners["kitHref"] == "https://koreansumilim.github.io/ai-income-finder/"
                  and mob_banners["cpHref"] == "https://link.coupang.com/a/jB7nvyfiEK",
                  f"{mob_banners}")
            mob_mid = pm.evaluate(
                """() => {
                    const c = document.querySelector('.tip-pick');
                    if (!c) return null;
                    const r = c.getBoundingClientRect();
                    return { w: Math.round(r.width), h: Math.round(r.height), href: document.querySelector('#coupang-mid-card').getAttribute('href'), overflow: document.documentElement.scrollWidth };
                }"""
            )
            check("slots.mobile_coupang_mid", "모바일 390px: 중간 쿠팡 팁 카드 노출(폭 390px 이내 · 링크 유지 · 가로 스크롤 0)",
                  mob_mid and mob_mid["w"] <= 390 and mob_mid["h"] > 80
                  and mob_mid["href"] == "https://link.coupang.com/a/jB68aTwTvw" and mob_mid["overflow"] <= 390,
                  f"{mob_mid}")
            ctx_m.close()

            # ================================================================
            # H. OG 이미지 생성 + 최종 콘솔/네트워크 점검
            # ================================================================
            make_og_image(browser, os.path.join(PREVIEWS, "og.png"))
            check("preview.og", "OG 공유 이미지 previews/og.png 생성(1200x630)", os.path.exists(os.path.join(PREVIEWS, "og.png")) and os.path.getsize(os.path.join(PREVIEWS, "og.png")) > 5000,
                  f"{os.path.getsize(os.path.join(PREVIEWS, 'og.png'))} bytes")
            for f in ["landing.png", "result.png", "result_full.png", "result_66_full.png", "mobile.png", "mobile_landing.png", "mobile_full.png", "slots_default.png", "slots_active.png"]:
                fp = os.path.join(PREVIEWS, f)
                check(f"preview.{f}", f"스크린샷 previews/{f} 저장", os.path.exists(fp) and os.path.getsize(fp) > 5000,
                      f"{os.path.getsize(fp) if os.path.exists(fp) else 0} bytes")

            check("console.errors0", "전체 테스트 세션 콘솔 에러 0건", len(tracker.console_errors) == 0, tracker.console_errors[:5] or "0")
            check("console.pageerrors0", "전체 테스트 세션 페이지 에러(예외) 0건", len(tracker.page_errors) == 0, tracker.page_errors[:5] or "0")
            check("network.external0", "외부 요청 0건 (100% 로컬 정적 리소스)", len(tracker.external_requests) == 0, tracker.external_requests[:5] or "0")
            check("network.failed0", "로컬 리소스 로드 실패 0건", len(tracker.failed_requests) == 0, tracker.failed_requests[:5] or "0")
            metrics["console_errors"] = tracker.console_errors
            metrics["page_errors"] = tracker.page_errors
            metrics["external_requests"] = tracker.external_requests
            metrics["failed_requests"] = tracker.failed_requests

            browser.close()
    finally:
        srv.terminate()
        try:
            srv.wait(timeout=5)
        except Exception:
            srv.kill()

    passed = sum(1 for r in results if r["ok"])
    failed = [r for r in results if not r["ok"]]
    report = {
        "project": "projects/baby-benefit-calc",
        "title": "2027 육아·출산 지원금 & 육아휴직 급여 모의계산기",
        "policy_standard_date": TODAY,
        "started_at": started_at,
        "finished_at": datetime.now(KST).isoformat(timespec="seconds"),
        "base_url": base_url,
        "summary": {"total": len(results), "passed": passed, "failed": len(failed)},
        "checks": results,
        "metrics": {k: v for k, v in metrics.items() if k not in ("copied_text",)},
        "copied_text_preview": metrics.get("copied_text", "")[:600],
    }
    with open(REPORT_PATH, "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)

    print("\n" + "=" * 60)
    print(f"결과: {passed}/{len(results)} 통과 · 실패 {len(failed)}건 · 리포트: {REPORT_PATH}")
    if failed:
        for r in failed:
            print(f"  FAIL {r['id']} :: {r['detail']}")
        sys.exit(1)


if __name__ == "__main__":
    main()
