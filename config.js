/* ==========================================================================
   2027 육아·출산 지원금 & 육아휴직 급여 모의계산기 — 사이트 설정
   --------------------------------------------------------------------------
   이 파일만 수정하면 사이트에 바로 반영됩니다. (빌드 과정 없음)

   1) 배포 주소
      - siteUrl: 배포 후 실제 주소(예: https://아이디.github.io/baby-benefit-calc/)
        를 넣으면 canonical·og:url·og:image와 "결과 링크 복사"가 절대 주소로 바뀝니다.
        비워 두면 현재 접속 주소를 그대로 사용합니다.

   2) 연결 배너 슬롯 — paidKit
      - enabled: true + url 입력 시 페이지 하단에 「AI 부수익 1분 진단기」로
        이어지는 안내 카드가 바로 표시됩니다.
      - url이 비어 있거나 enabled: false이면 슬롯은 숨김 상태로 유지됩니다.

   3) 쿠팡 파트너스 배너 슬롯 — coupangMidBanner(중간) · coupangBanner(하단)
      - coupangMidBanner — 입력 폼 바로 아래에 첫 로드부터 항상 노출되는 팁 카드
        (사이트 팔레트에 맞춘 네이티브 카드 · 카드 전체가 링크 · 아래에 조용한 쿠팡 파트너스 고지 문구).
      - coupangBanner — 페이지 하단에 노출되는 육아템 배너.
      - enabled: true + url 입력 시 disclosure(파트너스 고지 문구)와 함께 표시됩니다.
      - 링크는 새 창(target="_blank", rel="noopener sponsored")으로 열립니다.

   4) 문의·수정
      - 계산 기준(금액·상한액·기준일)은 app.js 상단 POLICY 객체에 모여 있습니다.
   ========================================================================== */

window.BABY_CALC_CONFIG = {
  siteName: '2027 육아·출산 지원금 계산기',
  publisherName: '육아지원금 계산기',

  /* 배포 주소 (예: https://아이디.github.io/baby-benefit-calc/). 비워 두면 현재 주소 사용 */
  siteUrl: 'https://koreansumilim.github.io/baby-benefit-calc/',

  /* AI 부수익 1분 진단기 연결 배너 슬롯 (2026-12-20 라이브 활성 — 육아지원금 계산 후 6문항 무료 진단으로 연결) */
  paidKit: {
    enabled: true,
    badge: '육아 중 부수익 루트',
    title: '육아하면서 하루 1시간, 나에게 맞는 AI 부수익 루트 찾기',
    description: '얼굴·인스타 공개 없이 집에서 시작할 수 있는 AI 부업 유형을 6문항 1분 진단으로 확인해 보세요.',
    bullets: [],
    priceLabel: '',
    priceNote: '',
    ctaLabel: '1분 무료 진단 해보기',
    url: 'https://koreansumilim.github.io/ai-income-finder/',
    note: '무료 · 회원가입 없음 · 답변은 브라우저에만 저장',
    rel: 'noopener'
  },

  /* 쿠팡 파트너스 중간 추천 카드 (입력 폼 바로 아래 · 첫 로드부터 항상 노출 · 네이티브 팁 카드) */
  coupangMidBanner: {
    enabled: true,
    kicker: '💡 육아 준비물 같이 챙기기',
    title: '출산·육아 준비물, 미리 챙겨 두면 덜 허둥대요',
    description: '코멧 퓨어 라이트 아기물티슈 캡형 120매 10개 — 매일 몇 장씩 쓰는 소모품이라 미리 챙겨 두면 편해요.',
    ctaLabel: '물티슈 살펴보기',
    url: 'https://link.coupang.com/a/jB68aTwTvw',
    disclosure: '이 포스팅은 쿠팡 파트너스 활동의 일환으로, 이에 따른 일정액의 수수료를 제공받습니다.'
  },

  /* 쿠팡 파트너스 하단 배너 슬롯 (페이지 하단 · 2026-12-20 라이브 활성 — 육아용품 단축 링크 연결) */
  coupangBanner: {
    enabled: true,
    badge: '쿠팡 파트너스',
    title: '목욕 시간이 편해지는 육아템 · 아토팜 탑투토 워시',
    description: '아토팜 탑투토 워시 460ml — 아기 목욕 시간에 부담 없는 순한 세정제',
    imageUrl: '',
    ctaLabel: '쿠팡에서 보기',
    url: 'https://link.coupang.com/a/jB7nvyfiEK',
    disclosure: '이 포스팅은 쿠팡 파트너스 활동의 일환으로, 이에 따른 일정액의 수수료를 제공받습니다.'
  }
};
