/* ==========================================================================
   2027 육아·출산 지원금 & 육아휴직 급여 모의계산기 — 사이트 설정
   --------------------------------------------------------------------------
   이 파일만 수정하면 사이트에 바로 반영됩니다. (빌드 과정 없음)

   1) 배포 주소
      - siteUrl: 배포 후 실제 주소(예: https://아이디.github.io/baby-benefit-calc/)
        를 넣으면 canonical·og:url·og:image와 "결과 링크 복사"가 절대 주소로 바뀝니다.
        비워 두면 현재 접속 주소를 그대로 사용합니다.

   2) 유료 상품 슬롯 — paidKit
      - enabled: true + url 입력 시 페이지 하단에 「육아 지원금·예방접종·가계부
        올인원 시트」 판매 카드가 바로 표시됩니다.
      - url이 비어 있거나 enabled: false이면 슬롯은 숨김 상태로 유지됩니다.

   3) 쿠팡 파트너스 배너 슬롯 — coupangBanner
      - enabled: true + url 입력 시 페이지 하단에 육아템 배너가 표시되고,
        disclosure(파트너스 고지 문구)가 함께 노출됩니다.
      - 링크는 새 창(target="_blank", rel="noopener sponsored")으로 열립니다.

   4) 문의·수정
      - 계산 기준(금액·상한액·기준일)은 app.js 상단 POLICY 객체에 모여 있습니다.
   ========================================================================== */

window.BABY_CALC_CONFIG = {
  siteName: '2027 육아·출산 지원금 계산기',
  publisherName: '육아지원금 계산기',

  /* 배포 주소 (예: https://아이디.github.io/baby-benefit-calc/). 비워 두면 현재 주소 사용 */
  siteUrl: 'https://koreansumilim.github.io/baby-benefit-calc/',

  /* 유료 「육아 지원금·예방접종·가계부 올인원 시트」 연결 슬롯 */
  paidKit: {
    enabled: false,
    badge: '유료 템플릿 · 준비 중',
    title: '육아 지원금·예방접종·가계부 올인원 시트',
    description: '받을 수 있는 지원금 신청 일정, 예방접종 기록, 육아 가계부를 한 파일에서 관리하는 구글 시트 템플릿이에요.',
    bullets: ['월별 지원금 입금 체크', '예방접종·검진 일정', '육아 가계부 요약'],
    priceLabel: '9,900원',
    priceNote: '출시 기념가 · 가격은 달라질 수 있어요',
    ctaLabel: '올인원 시트 미리보기',
    url: '',
    note: '결제는 연결한 판매 페이지에서 이루어집니다.'
  },

  /* 쿠팡 파트너스 육아템 배너 슬롯 (2026-12-20 라이브 활성 — 1팀 웹사이트 등록·육아용품 단축 링크 연결) */
  coupangBanner: {
    enabled: true,
    badge: '쿠팡 파트너스',
    title: '육아맘 필수 준비물 · 아기 물티슈 바로 보기',
    description: '코멧 퓨어 라이트 아기물티슈 캡형 120매 × 10팩 — 신생아·육아 가정 필수템',
    imageUrl: '',
    ctaLabel: '쿠팡에서 보기',
    url: 'https://link.coupang.com/a/jB68aTwTvw',
    disclosure: '이 포스팅은 쿠팡 파트너스 활동의 일환으로, 이에 따른 일정액의 수수료를 제공받습니다.'
  }
};
