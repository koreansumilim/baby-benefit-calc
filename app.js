/* ==========================================================================
   2027 육아·출산 지원금 & 육아휴직 급여 모의계산기 — 계산 로직 + UI
   --------------------------------------------------------------------------
   기준일: 2026-12-20
   - 보건복지부 「2027년 양육지원급여 개편방안」 (2026.12.3 보도참고자료,
     2026.12.2 국회 예산 의결): 2027년 1월 1일 이후 출생아부터
     아이맞이지원금 · 아동기본수당(0~1세 가정보육 가산금 포함)
   - 보건복지부 아동수당 지급 안내(2026.3.31) · 아동수당법(2026.3.20 개정)
   - 보건복지부 2026년 부모급여 안내 · 2026년 영유아보육료 단가
   - 국민행복카드 첫만남이용권 · 아동수당법 시행령 제10조의3
   - 고용보험법 시행령 제95조·제95조의3 (2026.9.18 시행)
   ========================================================================== */
(function () {
  'use strict';

  /* ------------------------------------------------------------------ *
   *  POLICY — 기준 데이터 (금액 단위: 원)
   * ------------------------------------------------------------------ */
  var POLICY = {
    standardDate: '2026-12-20',
    newRegimeFrom: '2027-01', // 2027년 1월 1일 이후 출생아 = 개편 제도
    childAllowanceMonths: 156, // 출생 월 ~ 만 13세 생일 도래 달의 전달 (13년 = 156개월)

    /* 현행(2026.12.31 이전 출생아) */
    firstVoucher: { first: 2000000, second: 3000000, third: 3000000 },
    parentBenefit: {
      age0: 1000000, // 0세(0~11개월) 월 100만원
      age1: 500000,  // 1세(12~23개월) 월 50만원
      months: 24,
      daycareFee0: 584000, // 2026년 0세반 영유아보육료
      daycareFee1: 515000, // 2026년 1세반 영유아보육료
      daycareCash0: 416000, // 0세 어린이집 이용 시 현금 차액 (100만 - 58.4만)
      daycareCash1: 0        // 1세 어린이집 이용 시 현금 차액 없음
    },
    oldRegions: {
      metro: { label: '수도권', monthly: 100000 },
      nonmetro: { label: '비수도권', monthly: 105000 },
      disadv_u: { label: '인구감소지역(우대)', monthly: 110000 },
      disadv_s: { label: '인구감소지역(특별)', monthly: 120000 }
    },

    /* 2027년 1월 1일 이후 출생아 (개편) */
    newRegions: {
      basic: { label: '기본지역', monthly: 200000, cashMonthly: 100000 },
      priority: { label: '우대지역', monthly: 300000, cashMonthly: 150000 }
    },
    matching: { // 아이맞이지원금 (출생 후 1년간 분기별 4회 지급)
      basic: { first: 10000000, second: 12000000, third: 15000000 },
      priority: { first: 15000000, second: 17000000, third: 20000000 }
    },
    homeCareBonus: { monthly: 300000, months: 24 }, // 0~1세 가정양육 가산금

    /* 육아휴직 급여 (2025.1.1 개편, 2026~2027년 동일) */
    leave: {
      floor: 700000,
      ratePctAfter6: 80,
      capAfter6: 1600000,
      caps: { 1: 2500000, 2: 2500000, 3: 2500000, 4: 2000000, 5: 2000000, 6: 2000000 },
      six66Caps: [2500000, 2500000, 3000000, 3500000, 4000000, 4500000], // 부모 각각 1~6개월차 상한
      six66MaxChildAgeMonths: 18 // 자녀 출생 후 18개월 이내
    }
  };

  /* ------------------------------------------------------------------ *
   *  유틸
   * ------------------------------------------------------------------ */
  function pad2(n) { return (n < 10 ? '0' : '') + n; }

  function clampInt(v, min, max) {
    v = Math.round(Number(v));
    if (!isFinite(v)) return min;
    return Math.max(min, Math.min(max, v));
  }

  function ymdOf(d) {
    return d.getFullYear() + '-' + pad2(d.getMonth() + 1) + '-' + pad2(d.getDate());
  }

  function currentYM() {
    var d = new Date();
    return d.getFullYear() + '-' + pad2(d.getMonth() + 1);
  }

  function parseYM(ym) {
    var m = /^(\d{4})-(\d{2})$/.exec(String(ym || ''));
    if (!m) return null;
    var y = Number(m[1]), mo = Number(m[2]);
    if (mo < 1 || mo > 12) return null;
    return { y: y, m: mo };
  }

  function addMonthsYM(ym, delta) {
    var p = parseYM(ym) || { y: 2027, m: 1 };
    var total = p.y * 12 + (p.m - 1) + delta;
    var y = Math.floor(total / 12);
    var m = (total % 12 + 12) % 12 + 1;
    return y + '-' + pad2(m);
  }

  function ymLabel(ym) {
    var p = parseYM(ym);
    return p ? p.y + '년 ' + p.m + '월' : String(ym || '');
  }

  /* 원 → 만원 표시 (소수 최대 2자리, 반올림) */
  function fmtMan(won) {
    var man = Math.round((Number(won) || 0) / 100) / 100; // 0.01만원 = 100원 단위
    return man.toLocaleString('ko-KR', { maximumFractionDigits: 2 });
  }

  function fmtManUnit(won) { return fmtMan(won) + '만원'; }

  function escapeHtml(s) {
    return String(s == null ? '' : s)
      .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;').replace(/'/g, '&#39;');
  }

  /* ------------------------------------------------------------------ *
   *  입력 정규화 / 제도 판별
   * ------------------------------------------------------------------ */
  var ORDERS = ['first', 'second', 'third'];
  var OLD_REGION_KEYS = ['metro', 'nonmetro', 'disadv_u', 'disadv_s'];
  var NEW_REGION_KEYS = ['basic', 'priority'];

  function normalizeInput(raw) {
    raw = raw || {};
    var order = ORDERS.indexOf(raw.order) >= 0 ? raw.order : 'first';
    var status = raw.status === 'born' ? 'born' : 'prenatal';
    var due = parseYM(raw.dueMonth) ? String(raw.dueMonth) : '2027-01';
    var age = clampInt(raw.ageMonths == null ? 0 : raw.ageMonths, 0, 107);
    var care = raw.care === 'daycare' ? 'daycare' : 'home';
    var leave = ['none', 'single', 'both66'].indexOf(raw.leave) >= 0 ? raw.leave : 'none';
    var wage = Math.max(0, Math.round(Number(raw.wage) || 0));
    var months = clampInt(raw.months == null ? 6 : raw.months, 1, 12);
    var wageA = Math.max(0, Math.round(Number(raw.wageA) || 0));
    var wageB = Math.max(0, Math.round(Number(raw.wageB) || 0));
    var monthsA = clampInt(raw.monthsA == null ? 6 : raw.monthsA, 1, 12);
    var monthsB = clampInt(raw.monthsB == null ? 6 : raw.monthsB, 1, 12);
    return {
      order: order, status: status, dueMonth: due, ageMonths: age,
      region: raw.region ? String(raw.region) : '',
      care: care, voucherPending: !!raw.voucherPending,
      leave: leave, wage: wage, months: months,
      wageA: wageA, monthsA: monthsA, wageB: wageB, monthsB: monthsB
    };
  }

  function resolvePeriod(input, now) {
    var nowYM = currentYM();
    if (now) nowYM = ymdOf(now).slice(0, 7);
    var isPrenatal = input.status === 'prenatal';
    var birthYM, ageMonths;
    if (isPrenatal) {
      birthYM = input.dueMonth;
      ageMonths = 0;
    } else {
      ageMonths = input.ageMonths;
      birthYM = addMonthsYM(nowYM, -ageMonths);
    }
    var regime = birthYM >= POLICY.newRegimeFrom ? 'new' : 'current';
    return { nowYM: nowYM, birthYM: birthYM, ageMonths: ageMonths, isPrenatal: isPrenatal, regime: regime };
  }

  function regimeOf(raw, now) {
    return resolvePeriod(normalizeInput(raw), now).regime;
  }

  function normalizeRegion(region, regime) {
    if (regime === 'new') {
      return region === 'priority' ? 'priority' : 'basic';
    }
    if (OLD_REGION_KEYS.indexOf(region) >= 0) return region;
    return 'metro';
  }

  /* ------------------------------------------------------------------ *
   *  육아휴직 급여
   * ------------------------------------------------------------------ */
  function leaveMonthCalc(wage, month, specialCap) {
    var ratePct, cap, type;
    if (specialCap) {
      ratePct = 100; cap = specialCap; type = 'six66';
    } else if (month <= 3) {
      ratePct = 100; cap = POLICY.leave.caps[month]; type = 'general';
    } else if (month <= 6) {
      ratePct = 100; cap = POLICY.leave.caps[month]; type = 'general';
    } else {
      ratePct = POLICY.leave.ratePctAfter6; cap = POLICY.leave.capAfter6; type = 'general';
    }
    var base = ratePct === 100 ? wage : Math.floor(wage * POLICY.leave.ratePctAfter6 / 100);
    var floorApplied = base < POLICY.leave.floor;
    var amount = Math.max(POLICY.leave.floor, Math.min(cap, base));
    return {
      month: month, amount: amount, base: base, ratePct: ratePct, cap: cap,
      floorApplied: floorApplied, type: type
    };
  }

  function generalSchedule(wage, months) {
    var list = [];
    for (var m = 1; m <= months; m++) list.push(leaveMonthCalc(wage, m, null));
    return list;
  }

  function six66Schedule(wage, months, sharedMonths) {
    var list = [];
    for (var m = 1; m <= months; m++) {
      var special = (m <= 6 && m <= sharedMonths) ? POLICY.leave.six66Caps[m - 1] : null;
      list.push(leaveMonthCalc(wage, m, special));
    }
    return list;
  }

  function sumEntries(list) {
    return list.reduce(function (s, e) { return s + e.amount; }, 0);
  }

  function buildLeave(input, ageMonths, isPrenatal) {
    if (input.leave === 'none') {
      return { type: 'none', eligible66: null, sharedMonths: 0, parents: [], total: 0, maxMonths: 0, notices: [] };
    }
    var notices = [];
    if (input.leave === 'single') {
      var entries = generalSchedule(input.wage, input.months);
      var total = sumEntries(entries);
      return {
        type: 'single', eligible66: null, sharedMonths: 0,
        parents: [{ key: 'parent', label: '부모 중 1명', wage: input.wage, months: input.months, entries: entries, total: total }],
        total: total, maxMonths: input.months, notices: notices
      };
    }
    // both66
    var eligible66 = isPrenatal || ageMonths < POLICY.leave.six66MaxChildAgeMonths;
    var shared = Math.min(input.monthsA, input.monthsB, 6);
    var entriesA, entriesB;
    if (eligible66) {
      entriesA = six66Schedule(input.wageA, input.monthsA, shared);
      entriesB = six66Schedule(input.wageB, input.monthsB, shared);
      if (input.monthsA !== input.monthsB && shared > 0 && shared < 6) {
        notices.push({
          kind: 'info',
          text: '6+6 특례 상한은 두 부모가 공통으로 사용한 ' + shared + '개월까지만 적용되고, 그 이후 달은 일반 기준(1~3개월 250만·4~6개월 200만 원 상한)이 적용돼요.'
        });
      }
    } else {
      entriesA = generalSchedule(input.wageA, input.monthsA);
      entriesB = generalSchedule(input.wageB, input.monthsB);
      notices.push({
        kind: 'warn',
        text: '자녀가 이미 생후 18개월을 넘어 6+6 부모육아휴직제 요건(출생 후 18개월 이내 사용)을 충족하기 어려워 일반 육아휴직 급여 기준으로 계산했어요.'
      });
    }
    var totalA = sumEntries(entriesA), totalB = sumEntries(entriesB);
    return {
      type: 'both66', eligible66: eligible66, sharedMonths: shared,
      parents: [
        { key: 'a', label: '부', wage: input.wageA, months: input.monthsA, entries: entriesA, total: totalA },
        { key: 'b', label: '모', wage: input.wageB, months: input.monthsB, entries: entriesB, total: totalB }
      ],
      total: totalA + totalB, maxMonths: Math.max(input.monthsA, input.monthsB), notices: notices
    };
  }

  /* ------------------------------------------------------------------ *
   *  핵심 계산
   * ------------------------------------------------------------------ */
  function calculate(raw, opts) {
    opts = opts || {};
    var now = opts.now ? new Date(String(opts.now).length <= 10 ? opts.now + 'T12:00:00+09:00' : opts.now) : new Date();
    var input = normalizeInput(raw);
    var period = resolvePeriod(input, now);
    var regime = period.regime;
    var isPrenatal = period.isPrenatal;
    var age = period.ageMonths;
    var birthYM = period.birthYM;
    var region = normalizeRegion(input.region, regime);
    var care = input.care;
    var order = input.order;

    var orderLabel = { first: '첫째', second: '둘째', third: '셋째 이상' }[order];
    var careLabel = care === 'daycare' ? '어린이집 이용' : '가정양육';

    var notices = [];
    var rows = [];
    var bands = [];
    var buckets = { lumpSum: 0, monthly: 0, leave: 0, total: 0 };
    var cash = { total: 0, nonCash: 0 };
    var regionLabel, basisLabel;
    var lumpLabel, monthlyLabel;

    if (regime === 'current') {
      /* ============ 현행: 2026.12.31 이전 출생아 ============ */
      var rinfo = POLICY.oldRegions[region];
      regionLabel = rinfo.label;
      basisLabel = '2026년 12월 31일 이전 출생 · 현행 기준';
      lumpLabel = '첫만남이용권';
      monthlyLabel = '부모급여 + 아동수당';

      /* 1) 첫만남이용권 */
      var voucherFace = POLICY.firstVoucher[order];
      var voucherEligible;
      if (isPrenatal) voucherEligible = true;
      else if (!input.voucherPending) voucherEligible = false;
      else voucherEligible = age < 24; // 출생일로부터 2년 이내
      var voucherAmount = voucherEligible ? voucherFace : 0;
      var voucherNote;
      if (isPrenatal) voucherNote = '출생 신고 후 1회 지급 · 국민행복카드 바우처 · 출생일부터 2년 내 사용';
      else if (voucherEligible) voucherNote = '아직 받지 않은 것으로 보고 포함했어요 (출생일부터 2년 내 사용)';
      else if (input.voucherPending && age >= 24) {
        voucherNote = '출생일로부터 2년이 지나 첫만남이용권 대상 기간이 지났어요';
        notices.push({ kind: 'warn', text: '첫만남이용권은 출생일로부터 2년이 지나 대상 기간이 지났어요. (이미 받은 금액은 제외했어요)' });
      } else {
        voucherNote = '이미 받은 것으로 보고 제외했어요 (아직 못 받았다면 아래 체크)';
      }

      /* 2) 부모급여 */
      var pb0Months = Math.max(0, 12 - age);
      var pb1Months = Math.max(0, 24 - Math.max(age, 12));
      var pb0 = pb0Months * POLICY.parentBenefit.age0;
      var pb1 = pb1Months * POLICY.parentBenefit.age1;
      var pbTotal = pb0 + pb1;
      var pbCash;
      if (care === 'daycare') {
        pbCash = pb0Months * POLICY.parentBenefit.daycareCash0 + pb1Months * POLICY.parentBenefit.daycareCash1;
      } else {
        pbCash = pbTotal;
      }
      var pbPeriodParts = [];
      if (pb0Months > 0) pbPeriodParts.push('0세 ' + pb0Months + '개월');
      if (pb1Months > 0) pbPeriodParts.push('1세 ' + pb1Months + '개월');
      var pbPeriod = pbPeriodParts.length ? pbPeriodParts.join(' + ') : '해당 없음';
      var pbNote;
      if (pbTotal === 0) pbNote = '만 2세(24개월)가 지나 지급 대상 기간이 끝났어요';
      else if (care === 'daycare') pbNote = '어린이집 이용: 0세 보육료 58.4만원 + 현금 41.6만원 / 1세 보육료 51.5만원 전액 지원(현금 차액 없음)';
      else pbNote = '가정양육: 전액 현금 지급';

      /* 3) 아동수당 */
      var caMonthly = rinfo.monthly;
      var caMonths = Math.max(0, POLICY.childAllowanceMonths - age);
      var caTotal = caMonthly * caMonths;
      var caNote = '2026년 만 9세 미만 → 2027년 만 10세 미만 → 2030년 만 13세 미만까지 단계 확대 · 이 아이는 만 13세 생일 전달까지 수령';

      /* rows */
      rows.push({
        key: 'firstVoucher', label: '첫만남이용권',
        basis: '출생 1회 · 첫째 200만원 / 둘째 이상 300만원 · 국민행복카드 바우처',
        period: voucherEligible ? '1회' : '제외',
        per: voucherEligible ? fmtManUnit(voucherFace) : '—',
        amount: voucherAmount, note: voucherNote
      });
      rows.push({
        key: 'parentBenefit', label: '부모급여',
        basis: '0세 월 100만원 · 1세 월 50만원 (만 2세 미만)',
        period: pbPeriod,
        per: '0세 100만원 · 1세 50만원',
        amount: pbTotal, note: pbNote
      });
      rows.push({
        key: 'childAllowance', label: '아동수당',
        basis: '월 ' + fmtManUnit(caMonthly) + ' (' + regionLabel + ') · 만 13세 미만까지',
        period: caMonths + '개월',
        per: '월 ' + fmtManUnit(caMonthly),
        amount: caTotal, note: caNote
      });

      /* bands */
      if (age < 12) {
        var b0m = 12 - age;
        var b0Monthly = POLICY.parentBenefit.age0 + caMonthly;
        bands.push({
          key: 'age0', label: '0세 (0~11개월)',
          detail: age === 0 ? '출생~11개월' : '현재 ' + age + '개월~11개월',
          months: b0m, monthly: b0Monthly,
          parts: [{ label: '부모급여', amount: POLICY.parentBenefit.age0 }, { label: '아동수당', amount: caMonthly }],
          amount: b0Monthly * b0m
        });
      }
      if (age < 24) {
        var b1from = Math.max(age, 12);
        var b1m = 24 - b1from;
        if (b1m > 0) {
          var b1Monthly = POLICY.parentBenefit.age1 + caMonthly;
          bands.push({
            key: 'age1', label: '1세 (12~23개월)', detail: b1from + '~23개월',
            months: b1m, monthly: b1Monthly,
            parts: [{ label: '부모급여', amount: POLICY.parentBenefit.age1 }, { label: '아동수당', amount: caMonthly }],
            amount: b1Monthly * b1m
          });
        }
      }
      var b2from = Math.max(age, 24);
      if (b2from < POLICY.childAllowanceMonths) {
        var b2m = POLICY.childAllowanceMonths - b2from;
        bands.push({
          key: 'age2', label: '2세~12세 (24개월~만 13세 전)', detail: b2from + '개월~155개월',
          months: b2m, monthly: caMonthly,
          parts: [{ label: '아동수당', amount: caMonthly }],
          amount: caMonthly * b2m
        });
      }

      buckets.lumpSum = voucherAmount;
      buckets.monthly = pbTotal + caTotal;

      cash.total = pbCash + caTotal; // 첫만남이용권은 바우처(비현금)
      cash.nonCash = voucherAmount + (pbTotal - pbCash); // 첫만남이용권 + 어린이집 보육료 차감분

      /* notices */
      if (isPrenatal) {
        notices.push({ kind: 'info', text: '2026년 12월 31일 이전 출생아라서 첫만남이용권·부모급여·아동수당(현행 제도) 기준으로 계산했어요.' });
      } else {
        notices.push({ kind: 'info', text: '이미 지나간 기간의 지원금은 제외하고, 지금부터 받을 수 있는 금액만 계산했어요.' });
        if (age < 24 && !input.voucherPending) {
          notices.push({ kind: 'info', text: '첫만남이용권은 이미 받은 것으로 보고 제외했어요. 아직 받지 않았다면 "출산 일시금을 아직 받지 않았어요"를 체크해 주세요.' });
        }
      }
      if (care === 'daycare' && pbTotal > 0) {
        notices.push({ kind: 'info', text: '어린이집 이용 시 부모급여는 보육료 차감 후 차액만 현금 지급돼요(0세 현금 41.6만원, 1세 현금 0원). 표의 부모급여 총액에는 어린이집 보육료로 지원되는 금액이 포함되어 있어요.' });
      }
      if (region === 'disadv_u' || region === 'disadv_s') {
        notices.push({ kind: 'info', text: '인구감소지역에서 아동수당을 지역사랑상품권으로 받으면 월 1만원이 추가돼요(인구감소지역 최대 월 13만원).' });
      }
    } else {
      /* ============ 개편: 2027.1.1 이후 출생아 ============ */
      var ninfo = POLICY.newRegions[region];
      regionLabel = ninfo.label;
      basisLabel = '2027년 1월 1일 이후 출생 · 개편 기준';
      lumpLabel = '아이맞이지원금';
      monthlyLabel = '아동기본수당 + 가정보육 가산금';

      /* 1) 아이맞이지원금 */
      var matchFace = POLICY.matching[region][order];
      var matchEligible;
      if (isPrenatal) matchEligible = true;
      else matchEligible = !!input.voucherPending;
      var matchAmount = matchEligible ? matchFace : 0;
      var matchNote;
      if (isPrenatal) matchNote = '출생 후 1년간 분기별 4회 현금 지급 · 사용처 제한 없음';
      else if (matchEligible) matchNote = '아직 받지 않은 것으로 보고 포함했어요 (출생 후 1년간 분기별 4회 지급)';
      else matchNote = '이미 받은 것으로 보고 제외했어요 (아직 못 받았다면 아래 체크)';

      /* 2) 아동기본수당 */
      var cbMonthly = ninfo.monthly;
      var cbCashMonthly = ninfo.cashMonthly;
      var cbMonths = Math.max(0, POLICY.childAllowanceMonths - age);
      var cbTotal = cbMonthly * cbMonths;

      /* 3) 가정보육 가산금 */
      var bonusMonths = care === 'home' ? Math.max(0, POLICY.homeCareBonus.months - age) : 0;
      var bonusTotal = bonusMonths * POLICY.homeCareBonus.monthly;

      /* rows */
      rows.push({
        key: 'matching', label: '아이맞이지원금',
        basis: '출생 후 1년 · 분기 4회 · ' + (order === 'first' ? '첫째 1,000만' : order === 'second' ? '둘째 1,200만' : '셋째 이상 1,500만') + '원' + (region === 'priority' ? ' + 우대 500만원' : ''),
        period: matchEligible ? '1회 (4회 분할)' : '제외',
        per: matchEligible ? fmtManUnit(matchFace) : '—',
        amount: matchAmount, note: matchNote
      });
      rows.push({
        key: 'childBasic', label: '아동기본수당',
        basis: '월 ' + fmtManUnit(cbMonthly) + ' (' + regionLabel + ' · 현금 ' + fmtManUnit(cbCashMonthly) + ' + 지역사랑상품권 등 ' + fmtManUnit(cbCashMonthly) + ') · 13세 미만',
        period: cbMonths + '개월',
        per: '월 ' + fmtManUnit(cbMonthly),
        amount: cbTotal, note: '13세 생일이 도래하는 달의 전달까지 지급 (최대 156개월)'
      });
      rows.push({
        key: 'homeBonus', label: '가정보육 가산금',
        basis: '0~1세(0~23개월) 가정양육 시 월 30만원 현금',
        period: bonusMonths > 0 ? bonusMonths + '개월' : '해당 없음',
        per: '월 30만원',
        amount: bonusTotal,
        note: care === 'home' ? (bonusMonths > 0 ? '어린이집을 이용하지 않는 0~1세 아동에게 추가 지급' : '만 2세(24개월)가 지나 지급 대상 기간이 끝났어요') : '어린이집 이용 시 미지급 (영유아보육료 별도 지원)'
      });

      /* bands */
      if (age < 24) {
        var nb0m = 24 - age;
        var nbParts = [{ label: '아동기본수당', amount: cbMonthly }];
        if (care === 'home') nbParts.push({ label: '가정보육 가산금', amount: POLICY.homeCareBonus.monthly });
        var nb0Monthly = cbMonthly + (care === 'home' ? POLICY.homeCareBonus.monthly : 0);
        bands.push({
          key: 'age01', label: '0~1세 (0~23개월)',
          detail: age === 0 ? '출생~23개월' : '현재 ' + age + '개월~23개월',
          months: nb0m, monthly: nb0Monthly, parts: nbParts, amount: nb0Monthly * nb0m
        });
      }
      var nb2from = Math.max(age, 24);
      if (nb2from < POLICY.childAllowanceMonths) {
        var nb2m = POLICY.childAllowanceMonths - nb2from;
        bands.push({
          key: 'age2', label: '2세~12세 (24개월~만 13세 전)', detail: nb2from + '개월~155개월',
          months: nb2m, monthly: cbMonthly,
          parts: [{ label: '아동기본수당', amount: cbMonthly }],
          amount: cbMonthly * nb2m
        });
      }

      buckets.lumpSum = matchAmount;
      buckets.monthly = cbTotal + bonusTotal;

      cash.total = matchAmount + cbCashMonthly * cbMonths + bonusTotal;
      cash.nonCash = (cbMonthly - cbCashMonthly) * cbMonths;

      /* notices */
      if (isPrenatal) {
        if (input.dueMonth >= '2027-01' && input.dueMonth <= '2027-06') {
          notices.push({ kind: 'info', text: '2027년 1~6월 출생아는 출생 월부터 기존 첫만남이용권·부모급여·아동수당을 먼저 받고, 2027년 7월 이후 차액을 일괄 정산받아요. 위 금액은 최종 지원 총액 기준이에요.' });
        }
        notices.push({ kind: 'info', text: '2027년 1월 1일 이후 출생아부터 적용되는 아이맞이지원금·아동기본수당(개편 기준)으로 계산했어요.' });
      } else {
        notices.push({ kind: 'info', text: '이미 지나간 기간의 지원금은 제외하고, 지금부터 받을 수 있는 금액만 계산했어요.' });
        if (!input.voucherPending) {
          notices.push({ kind: 'info', text: '아이맞이지원금은 이미 받은 것으로 보고 제외했어요. 아직 받지 않았다면 "출산 일시금을 아직 받지 않았어요"를 체크해 주세요.' });
        }
      }
      if (care === 'daycare') {
        notices.push({ kind: 'info', text: '어린이집 이용 0~1세는 가정보육 가산금(월 30만원)이 지급되지 않아요. 영유아보육료(0~2세)는 별도로 지원돼요(2027년 지원단가 6% 인상 예정).' });
      }
      if (region === 'priority') {
        notices.push({ kind: 'info', text: '우대지역은 행정안전부 지방우대지수에 따라 정해지며 인구감소지역과 반드시 같지는 않아요. 세부 지역 명단·시행 세칙은 추후 공식 발표로 확인하세요.' });
      }
      if (isPrenatal) {
        notices.push({ kind: 'info', text: '2027년 7월부터 개편 급여가 시행되고, 2027년 1월 1일 이후 출생아부터 소급 적용돼요.' });
      }
    }

    /* 4) 육아휴직 급여 */
    var leave = buildLeave(input, age, isPrenatal);
    buckets.leave = leave.total;
    cash.total += leave.total; // 육아휴직 급여는 휴직 중 전액 현금 지급
    if (leave.type === 'single') {
      rows.push({
        key: 'leave', label: '육아휴직 급여 (부모 중 1명)',
        basis: '1~3개월 250만 · 4~6개월 200만 · 7개월~ 160만원 상한 (하한 70만원)',
        period: input.months + '개월',
        per: '구간별',
        amount: leave.total,
        note: '통상임금 ' + fmtManUnit(input.wage) + ' 기준 · 사후지급금 폐지(휴직 중 전액 지급)'
      });
    } else if (leave.type === 'both66') {
      leave.parents.forEach(function (p) {
        rows.push({
          key: 'leave-' + p.key, label: '육아휴직 급여 — ' + p.label,
          basis: leave.eligible66 ? '6+6 부모육아휴직제 (부모 각각 첫 6개월 250·250·300·350·400·450만원 상한)' : '일반 기준 (1~3개월 250만 · 4~6개월 200만 · 7개월~ 160만원)',
          period: p.months + '개월',
          per: '구간별',
          amount: p.total,
          note: '통상임금 ' + fmtManUnit(p.wage) + ' 기준 · 하한 70만원'
        });
      });
    }
    leave.notices.forEach(function (n) { notices.push(n); });
    if (leave.type !== 'none') {
      notices.push({ kind: 'info', text: '육아휴직 급여는 고용보험 피보험단위기간 180일 이상 등 수급 요건을 충족해야 지급돼요. 휴직 시작일 기준 통상임금으로 계산했어요.' });
    }

    buckets.total = buckets.lumpSum + buckets.monthly + buckets.leave;

    /* 시나리오 칩 */
    var scenario = [];
    if (isPrenatal) {
      scenario.push(ymLabel(birthYM) + ' 출생 예정');
    } else {
      var y = Math.floor(age / 12), mm = age % 12;
      var ageTxt = age + '개월' + (age >= 12 ? ' (만 ' + y + '세' + (mm ? ' ' + mm + '개월' : '') + ')' : '');
      scenario.push(ymLabel(birthYM) + '생 · 현재 ' + ageTxt);
    }
    scenario.push(orderLabel);
    scenario.push(careLabel);
    scenario.push(regionLabel);
    if (leave.type === 'single') scenario.push('육아휴직 ' + input.months + '개월');
    if (leave.type === 'both66') scenario.push(leave.eligible66 ? '부모 모두 6+6' : '부모 모두 육아휴직');

    var totalLabel = isPrenatal
      ? '태어나서 만 13세까지 받는 예상 지원금'
      : '지금부터 받을 수 있는 예상 지원금';

    var result = {
      input: input,
      nowYM: period.nowYM,
      birthYM: birthYM,
      ageMonths: age,
      isPrenatal: isPrenatal,
      regime: regime,
      region: region,
      regionLabel: regionLabel,
      orderLabel: orderLabel,
      careLabel: careLabel,
      basisLabel: basisLabel,
      lumpLabel: lumpLabel,
      monthlyLabel: monthlyLabel,
      totalLabel: totalLabel,
      rows: rows,
      bands: bands,
      leave: leave,
      buckets: buckets,
      cash: cash,
      notices: notices,
      scenario: scenario
    };
    return result;
  }

  /* ------------------------------------------------------------------ *
   *  공유 텍스트 / URL 파라미터
   * ------------------------------------------------------------------ */
  function buildShareText(r, url) {
    var lines = [];
    lines.push('[2027 육아·출산 지원금 모의계산]');
    lines.push(r.scenario.join(' · '));
    if (r.totalLabel) lines.push('');
    lines.push('총 예상 지원금 ' + fmtManUnit(r.buckets.total) + ' (' + r.totalLabel + ')');
    lines.push('· 출산 일시금(' + r.lumpLabel + '): ' + fmtManUnit(r.buckets.lumpSum));
    lines.push('· 월 지원금(' + r.monthlyLabel + '): ' + fmtManUnit(r.buckets.monthly));
    lines.push('· 육아휴직 급여: ' + fmtManUnit(r.buckets.leave));
    lines.push('');
    r.bands.forEach(function (b) {
      lines.push(b.label + ' — 월 ' + fmtManUnit(b.monthly) + ' × ' + b.months + '개월 = ' + fmtManUnit(b.amount));
    });
    if (r.leave.type === 'single') {
      lines.push('육아휴직 급여 ' + r.input.months + '개월: ' + fmtManUnit(r.leave.total));
    } else if (r.leave.type === 'both66') {
      lines.push('육아휴직 급여 (' + (r.leave.eligible66 ? '6+6' : '일반') + '): ' + r.leave.parents.map(function (p) {
        return p.label + ' ' + p.months + '개월 ' + fmtManUnit(p.total);
      }).join(' / ') + ' · 합계 ' + fmtManUnit(r.leave.total));
    }
    lines.push('');
    lines.push('※ 보건복지부·고용노동부 공개 기준 참고용 모의계산 (기준일 ' + POLICY.standardDate + ')');
    if (url) lines.push('내 조건으로 계산하기: ' + url);
    lines.push('#육아지원금 #출산지원금 #2027육아지원금 #육아휴직급여 #아동기본수당');
    return lines.join('\n');
  }

  function paramsFromInput(raw) {
    var input = normalizeInput(raw);
    var sp = new URLSearchParams();
    sp.set('order', input.order);
    sp.set('status', input.status);
    if (input.status === 'prenatal') sp.set('due', input.dueMonth);
    else sp.set('age', String(input.ageMonths));
    sp.set('region', input.region || '');
    sp.set('care', input.care);
    if (input.voucherPending) sp.set('vp', '1');
    sp.set('leave', input.leave);
    if (input.leave !== 'none') {
      sp.set('wage', String(input.wage));
      sp.set('months', String(input.months));
    }
    if (input.leave === 'both66') {
      sp.set('wageA', String(input.wageA));
      sp.set('monthsA', String(input.monthsA));
      sp.set('wageB', String(input.wageB));
      sp.set('monthsB', String(input.monthsB));
    }
    return sp;
  }

  function inputFromParams(search) {
    var sp = new URLSearchParams(search);
    if (!sp.toString()) return null;
    var out = {};
    if (sp.has('order')) out.order = sp.get('order');
    if (sp.has('status')) out.status = sp.get('status');
    if (sp.has('due')) out.dueMonth = sp.get('due');
    if (sp.has('age')) out.ageMonths = Number(sp.get('age'));
    if (sp.has('region')) out.region = sp.get('region');
    if (sp.has('care')) out.care = sp.get('care');
    if (sp.has('vp')) out.voucherPending = sp.get('vp') === '1';
    if (sp.has('leave')) out.leave = sp.get('leave');
    if (sp.has('wage')) out.wage = Number(sp.get('wage'));
    if (sp.has('months')) out.months = Number(sp.get('months'));
    if (sp.has('wageA')) out.wageA = Number(sp.get('wageA'));
    if (sp.has('monthsA')) out.monthsA = Number(sp.get('monthsA'));
    if (sp.has('wageB')) out.wageB = Number(sp.get('wageB'));
    if (sp.has('monthsB')) out.monthsB = Number(sp.get('monthsB'));
    return out;
  }

  /* ------------------------------------------------------------------ *
   *  DOM UI
   * ------------------------------------------------------------------ */
  var CONFIG = window.BABY_CALC_CONFIG || {};
  var lastResult = null;
  var toastTimer = null;
  var regionOptionsRegime = null;

  var DEFAULTS = {
    order: 'first', status: 'prenatal', dueMonth: '2027-01', ageMonths: 0,
    region: 'basic', care: 'home', voucherPending: false,
    leave: 'none', wage: 3500000, months: 6,
    wageA: 4000000, monthsA: 6, wageB: 4000000, monthsB: 6
  };

  function $(sel, root) { return (root || document).querySelector(sel); }
  function $all(sel, root) { return Array.prototype.slice.call((root || document).querySelectorAll(sel)); }

  function showToast(msg) {
    var t = $('#toast');
    if (!t) return;
    t.textContent = msg;
    t.hidden = false;
    clearTimeout(toastTimer);
    toastTimer = setTimeout(function () { t.hidden = true; }, 2800);
  }

  function copyText(text) {
    if (navigator.clipboard && navigator.clipboard.writeText) {
      return navigator.clipboard.writeText(text).then(function () { return true; }, function () { return fallbackCopy(text); });
    }
    return Promise.resolve(fallbackCopy(text));
  }

  function fallbackCopy(text) {
    try {
      var ta = document.createElement('textarea');
      ta.value = text;
      ta.setAttribute('readonly', '');
      ta.style.position = 'fixed';
      ta.style.top = '-1000px';
      document.body.appendChild(ta);
      ta.select();
      var ok = document.execCommand('copy');
      document.body.removeChild(ta);
      return ok;
    } catch (e) { return false; }
  }

  function populateDueMonth() {
    var sel = $('#due-month');
    if (!sel) return;
    var html = '';
    for (var i = 0; i < 13; i++) {
      var ym = addMonthsYM('2026-12', i);
      var label;
      if (ym === '2026-12') label = '2026년 12월 (현행 제도)';
      else if (ym <= '2027-06') label = ymLabel(ym) + ' (개편 제도 · 7월 차액 정산)';
      else label = ymLabel(ym) + ' (개편 제도)';
      html += '<option value="' + ym + '">' + label + '</option>';
    }
    sel.innerHTML = html;
    sel.value = DEFAULTS.dueMonth;
  }

  function populateAgeMonths() {
    var sel = $('#age-months');
    if (!sel) return;
    var html = '';
    for (var y = 0; y <= 8; y++) {
      html += '<optgroup label="만 ' + y + '세 (' + (y * 12) + '~' + (y * 12 + 11) + '개월)">';
      for (var m = 0; m < 12; m++) {
        var mo = y * 12 + m;
        var label = mo === 0 ? '0개월 (태어난 달)' : mo + '개월' + (m === 0 ? ' (만 ' + y + '세)' : '');
        html += '<option value="' + mo + '">' + label + '</option>';
      }
      html += '</optgroup>';
    }
    sel.innerHTML = html;
    sel.value = '0';
  }

  function populateLeaveMonths() {
    var html = '';
    for (var m = 1; m <= 12; m++) html += '<option value="' + m + '">' + m + '개월</option>';
    ['#leave-months', '#months-a', '#months-b'].forEach(function (sel) {
      var el = $(sel);
      if (el) { el.innerHTML = html; el.value = '6'; }
    });
  }

  function populateRegion(regime, preferred) {
    var sel = $('#region');
    if (!sel) return;
    var opts = regime === 'new'
      ? [['basic', '기본지역 (아동기본수당 월 20만원 · 아이맞이 기본)'], ['priority', '지방 우대지역 (월 30만원 · 아이맞이 +500만원)']]
      : [['metro', '수도권 (아동수당 월 10만원)'], ['nonmetro', '비수도권 (월 10.5만원)'], ['disadv_u', '인구감소지역 우대 (월 11만원)'], ['disadv_s', '인구감소지역 특별 (월 12만원)']];
    var keys = opts.map(function (o) { return o[0]; });
    var current = preferred || sel.value;
    var value = keys.indexOf(current) >= 0 ? current : keys[0];
    sel.innerHTML = opts.map(function (o) { return '<option value="' + o[0] + '">' + o[1] + '</option>'; }).join('');
    sel.value = value;
    sel.setAttribute('data-regime', regime);
    regionOptionsRegime = regime;
    var hint = $('#region-hint');
    if (hint) {
      hint.textContent = regime === 'new'
        ? '2027년 개편 기준: 기본지역 / 지방 우대지역(지방우대지수 기준). 확실하지 않으면 기본지역으로 두세요.'
        : '현행 아동수당 기준: 수도권 월 10만 · 비수도권 10.5만 · 인구감소지역 11~12만원. 모르면 수도권으로 두세요.';
    }
  }

  function readFormInput() {
    var orderEl = $('input[name="order"]:checked');
    var statusEl = $('input[name="status"]:checked');
    var careEl = $('input[name="care"]:checked');
    var leaveEl = $('input[name="leave"]:checked');
    var num = function (sel, fb) {
      var el = $(sel);
      var v = el ? Number(String(el.value).replace(/[^\d.]/g, '')) : NaN;
      return isFinite(v) && el && String(el.value) !== '' ? v : fb;
    };
    return {
      order: orderEl ? orderEl.value : 'first',
      status: statusEl ? statusEl.value : 'prenatal',
      dueMonth: $('#due-month') ? $('#due-month').value : DEFAULTS.dueMonth,
      ageMonths: $('#age-months') ? Number($('#age-months').value) : 0,
      region: $('#region') ? $('#region').value : '',
      care: careEl ? careEl.value : 'home',
      voucherPending: $('#voucher-pending') ? $('#voucher-pending').checked : false,
      leave: leaveEl ? leaveEl.value : 'none',
      wage: num('#wage', DEFAULTS.wage),
      months: num('#leave-months', DEFAULTS.months),
      wageA: num('#wage-a', DEFAULTS.wageA),
      monthsA: num('#months-a', DEFAULTS.monthsA),
      wageB: num('#wage-b', DEFAULTS.wageB),
      monthsB: num('#months-b', DEFAULTS.monthsB)
    };
  }

  function writeFormInput(input) {
    var inp = normalizeInput(Object.assign({}, DEFAULTS, input || {}));
    var setRadio = function (name, value) {
      var el = document.querySelector('input[name="' + name + '"][value="' + value + '"]');
      if (el) el.checked = true;
    };
    setRadio('order', inp.order);
    setRadio('status', inp.status);
    setRadio('care', inp.care);
    setRadio('leave', inp.leave);
    if ($('#due-month')) $('#due-month').value = inp.dueMonth;
    if ($('#age-months')) $('#age-months').value = String(inp.ageMonths);
    if ($('#voucher-pending')) $('#voucher-pending').checked = !!inp.voucherPending;
    if ($('#wage')) $('#wage').value = String(inp.wage);
    if ($('#leave-months')) $('#leave-months').value = String(inp.months);
    if ($('#wage-a')) $('#wage-a').value = String(inp.wageA);
    if ($('#months-a')) $('#months-a').value = String(inp.monthsA);
    if ($('#wage-b')) $('#wage-b').value = String(inp.wageB);
    if ($('#months-b')) $('#months-b').value = String(inp.monthsB);
  }

  function syncFieldVisibility(input, regime) {
    var isPrenatal = input.status !== 'born';
    var dueWrap = $('#due-wrap'), ageWrap = $('#age-wrap'), pendingWrap = $('#pending-wrap');
    if (dueWrap) dueWrap.hidden = !isPrenatal;
    if (ageWrap) ageWrap.hidden = isPrenatal;
    if (pendingWrap) pendingWrap.hidden = isPrenatal;
    var singleFields = $('#leave-single-fields'), bothFields = $('#leave-both-fields');
    if (singleFields) singleFields.hidden = input.leave !== 'single';
    if (bothFields) bothFields.hidden = input.leave !== 'both66';
    var dueHint = $('#due-hint');
    if (dueHint) {
      dueHint.textContent = regime === 'new'
        ? '2027년 1월 1일 이후 출생아부터 아이맞이지원금·아동기본수당으로 개편돼요. 1~6월 출생아는 7월 이후 차액을 정산받아요.'
        : '2026년 12월 31일 이전 출생아는 첫만남이용권·부모급여·아동수당(현행 제도)이 유지돼요.';
    }
    var ageHint = $('#age-hint');
    if (ageHint) {
      ageHint.textContent = '이미 지나간 기간의 지원금은 제외하고 지금부터 받을 수 있는 금액만 계산해요.';
    }
  }

  function recalc(opts) {
    opts = opts || {};
    var raw = readFormInput();
    var pre = resolvePeriod(normalizeInput(raw), new Date());
    if (regionOptionsRegime !== pre.regime) {
      populateRegion(pre.regime, raw.region);
      raw.region = $('#region') ? $('#region').value : '';
    } else if (!$('#region').value) {
      populateRegion(pre.regime, raw.region);
      raw.region = $('#region').value;
    }
    syncFieldVisibility(raw, pre.regime);
    var result = calculate(raw, {});
    lastResult = result;
    renderResult(result);
    if (opts.updateUrl) {
      try {
        var sp = paramsFromInput(raw);
        // normalize region to resolved one
        sp.set('region', result.region);
        var q = sp.toString();
        if (q) history.replaceState(null, '', location.pathname + '?' + q);
      } catch (e) { /* file:// 등에서는 무시 */ }
    }
    return result;
  }

  function chipHtml(text) { return '<li class="scenario-chip">' + escapeHtml(text) + '</li>'; }

  function renderResult(r) {
    var card = $('#result-card');
    if (card) card.setAttribute('data-regime', r.regime);

    var sc = $('#result-scenario');
    if (sc) sc.innerHTML = r.scenario.map(chipHtml).join('');

    var badge = $('#result-basis-badge');
    if (badge) {
      badge.textContent = r.basisLabel;
      badge.setAttribute('data-regime', r.regime);
    }

    var tl = $('#result-total-label');
    if (tl) tl.textContent = r.totalLabel;

    var tt = $('#result-total');
    if (tt) { tt.setAttribute('data-won', String(r.buckets.total)); tt.textContent = fmtMan(r.buckets.total); }

    var tsub = $('#result-total-sub');
    if (tsub) {
      tsub.textContent = '출산 일시금 + 월 지원금 + 육아휴직 급여 합계 · 지자체 추가 지원금 제외';
    }

    var setBucket = function (id, won, subId, subText) {
      var el = $('#' + id);
      if (el) { el.setAttribute('data-won', String(won)); el.textContent = fmtMan(won); }
      var sub = $('#' + subId);
      if (sub) sub.textContent = subText;
    };
    setBucket('result-lump', r.buckets.lumpSum, 'result-lump-sub', r.lumpLabel);
    setBucket('result-monthly', r.buckets.monthly, 'result-monthly-sub', r.monthlyLabel);
    setBucket('result-leave', r.buckets.leave, 'result-leave-sub',
      r.leave.type === 'none' ? '사용 안 함' : r.leave.type === 'single' ? '부모 중 1명 · ' + r.input.months + '개월' : (r.leave.eligible66 ? '맞벌이 부모 모두 6+6' : '맞벌이 부모 모두 (일반 기준)'));

    var cashText = $('#result-cash-text');
    if (cashText) {
      if (r.cash.nonCash > 0) {
        cashText.textContent = '현금 수령 약 ' + fmtManUnit(r.cash.total) + ' · 바우처·지역사랑상품권 등 ' + fmtManUnit(r.cash.nonCash) + ' 포함';
      } else {
        cashText.textContent = '현금 수령 약 ' + fmtManUnit(r.cash.total) + ' · 전액 현금';
      }
    }

    var noticesEl = $('#result-notices');
    if (noticesEl) {
      if (!r.notices.length) {
        noticesEl.hidden = true;
        noticesEl.innerHTML = '';
      } else {
        noticesEl.hidden = false;
        noticesEl.innerHTML = r.notices.map(function (n) {
          var cls = n.kind === 'warn' ? 'notice-item notice-warn' : 'notice-item';
          return '<p class="' + cls + '"><span class="notice-dot" aria-hidden="true"></span>' + escapeHtml(n.text) + '</p>';
        }).join('');
      }
    }

    /* items tbody */
    var itemsBody = $('#items-tbody');
    if (itemsBody) {
      itemsBody.innerHTML = r.rows.map(function (row) {
        return '<tr data-key="' + escapeHtml(row.key) + '">' +
          '<th scope="row" data-label="항목"><span class="row-label">' + escapeHtml(row.label) + '</span>' +
            (row.note ? '<span class="row-note">' + escapeHtml(row.note) + '</span>' : '') + '</th>' +
          '<td data-label="지원 기준">' + escapeHtml(row.basis) + '</td>' +
          '<td data-label="기간">' + escapeHtml(row.period) + '</td>' +
          '<td class="num" data-label="월·1회 금액">' + escapeHtml(row.per) + '</td>' +
          '<td class="num amount-cell" data-label="총액" data-won="' + row.amount + '">' + fmtMan(row.amount) + '만원</td>' +
          '</tr>';
      }).join('');
    }
    var itemsTotal = $('#items-total');
    if (itemsTotal) itemsTotal.innerHTML = '<span data-won="' + r.buckets.total + '">' + fmtMan(r.buckets.total) + '</span>만원';

    var itemsNote = $('#items-note');
    if (itemsNote) {
      itemsNote.textContent = (r.regime === 'current' && r.input.care === 'daycare')
        ? '어린이집 이용 시 부모급여 총액에는 보육료로 지원되는 금액이 포함되어 있어요. 금액은 만원 단위로 반올림 표시했어요.'
        : '금액은 만원 단위로 반올림 표시했어요.';
    }

    /* bands tbody */
    var bandsBody = $('#bands-tbody');
    if (bandsBody) {
      bandsBody.innerHTML = r.bands.map(function (b) {
        var parts = b.parts.map(function (p) { return p.label + ' ' + fmtMan(p.amount) + '만원'; }).join(' + ');
        return '<tr data-key="' + escapeHtml(b.key) + '">' +
          '<th scope="row" data-label="연령 구간"><span class="row-label">' + escapeHtml(b.label) + '</span><span class="row-note">' + escapeHtml(b.detail) + '</span></th>' +
          '<td data-label="월 지원금 구성">' + escapeHtml(parts) + '</td>' +
          '<td class="num" data-label="남은 개월">' + b.months + '개월</td>' +
          '<td class="num" data-label="월 합계" data-won="' + b.monthly + '">' + fmtMan(b.monthly) + '만원</td>' +
          '<td class="num amount-cell" data-label="총액" data-won="' + b.amount + '">' + fmtMan(b.amount) + '만원</td>' +
          '</tr>';
      }).join('');
    }

    /* leave table */
    var leaveBlock = $('#leave-block');
    if (leaveBlock) {
      if (r.leave.type === 'none') {
        leaveBlock.hidden = true;
      } else {
        leaveBlock.hidden = false;
        var thead = $('#leave-thead'), tbody = $('#leave-tbody'), tfoot = $('#leave-tfoot');
        var maxM = r.leave.maxMonths;
        if (r.leave.type === 'single') {
          var p0 = r.leave.parents[0];
          thead.innerHTML = '<tr><th scope="col">개월차</th><th scope="col" class="num">월 급여</th><th scope="col">적용 기준</th><th scope="col" class="num">누적</th></tr>';
          var cum = 0;
          tbody.innerHTML = p0.entries.map(function (e) {
            cum += e.amount;
            var basisTxt = e.type === 'general'
              ? (e.ratePct === 100 ? '통상임금 100%' : '통상임금 80%') + ' · 상한 ' + fmtMan(e.cap) + '만원' + (e.floorApplied ? ' · 하한 70만원 적용' : '')
              : '6+6 상한 ' + fmtMan(e.cap) + '만원';
            return '<tr data-month="' + e.month + '">' +
              '<th scope="row" data-label="개월차">' + e.month + '개월차</th>' +
              '<td class="num" data-label="월 급여" data-won="' + e.amount + '">' + fmtMan(e.amount) + '만원</td>' +
              '<td data-label="적용 기준">' + escapeHtml(basisTxt) + '</td>' +
              '<td class="num" data-label="누적">' + fmtMan(cum) + '만원</td>' +
              '</tr>';
          }).join('');
          tfoot.innerHTML = '<tr><th scope="row" colspan="3">총 ' + p0.months + '개월 합계</th><td class="num" data-label="총 ' + p0.months + '개월 합계" data-won="' + p0.total + '">' + fmtMan(p0.total) + '만원</td></tr>';
        } else {
          var pa = r.leave.parents[0], pb = r.leave.parents[1];
          thead.innerHTML = '<tr><th scope="col">개월차</th><th scope="col" class="num">부 월 급여</th><th scope="col" class="num">모 월 급여</th><th scope="col" class="num">합계</th><th scope="col">비고</th></tr>';
          var rowHtml = '';
          var cumA = 0, cumB = 0, totalCum = 0;
          for (var m = 1; m <= maxM; m++) {
            var ea = pa.entries[m - 1], eb = pb.entries[m - 1];
            var aWon = ea ? ea.amount : 0, bWon = eb ? eb.amount : 0;
            if (ea) cumA += aWon;
            if (eb) cumB += bWon;
            totalCum = cumA + cumB;
            var memo = [];
            if (ea && ea.type === 'six66') memo.push('부 6+6 상한 ' + fmtMan(ea.cap) + '만');
            if (eb && eb.type === 'six66') memo.push('모 6+6 상한 ' + fmtMan(eb.cap) + '만');
            if (ea && ea.floorApplied) memo.push('부 하한 70만 적용');
            if (eb && eb.floorApplied) memo.push('모 하한 70만 적용');
            if (!ea) memo.push('부 휴직 종료');
            if (!eb) memo.push('모 휴직 종료');
            if (!memo.length) memo.push('일반 상한 ' + fmtMan((ea || eb).cap) + '만');
            rowHtml += '<tr data-month="' + m + '">' +
              '<th scope="row" data-label="개월차">' + m + '개월차</th>' +
              '<td class="num" data-label="부 월 급여" data-won="' + aWon + '">' + fmtMan(aWon) + '만원</td>' +
              '<td class="num" data-label="모 월 급여" data-won="' + bWon + '">' + fmtMan(bWon) + '만원</td>' +
              '<td class="num" data-label="합계" data-won="' + (aWon + bWon) + '">' + fmtMan(aWon + bWon) + '만원</td>' +
              '<td data-label="비고">' + escapeHtml(memo.join(' · ')) + '</td>' +
              '</tr>';
          }
          tbody.innerHTML = rowHtml;
          tfoot.innerHTML = '<tr><th scope="row" colspan="1">합계</th>' +
            '<td class="num" data-label="부 합계" data-won="' + pa.total + '">' + fmtMan(pa.total) + '만원</td>' +
            '<td class="num" data-label="모 합계" data-won="' + pb.total + '">' + fmtMan(pb.total) + '만원</td>' +
            '<td class="num" data-label="총 합계" data-won="' + r.leave.total + '">' + fmtMan(r.leave.total) + '만원</td>' +
            '<td data-label="적용">' + (r.leave.eligible66 ? '6+6 특례(공통 ' + r.leave.sharedMonths + '개월)' : '일반 기준') + '</td></tr>';
        }
      }
    }
  }

  /* ------------------------------------------------------------------ *
   *  공유 / 설정 슬롯
   * ------------------------------------------------------------------ */
  function siteBase() {
    var url = (CONFIG.siteUrl || '').trim();
    if (url) return url.replace(/\/?$/, '/');
    return location.origin + location.pathname;
  }

  function buildShareUrl() {
    var result = lastResult || calculate(readFormInput(), {});
    var sp = paramsFromInput(readFormInput());
    sp.set('region', result.region);
    return siteBase() + '?' + sp.toString();
  }

  function applySiteMeta() {
    var url = (CONFIG.siteUrl || '').trim();
    if (!url) return;
    var base = url.replace(/\/?$/, '/');
    var canon = document.querySelector('link[rel="canonical"]');
    if (canon) canon.setAttribute('href', base);
    var ogUrl = document.querySelector('meta[property="og:url"]');
    if (ogUrl) ogUrl.setAttribute('content', base);
    var ogImg = document.querySelector('meta[property="og:image"]');
    if (ogImg) ogImg.setAttribute('content', base + 'previews/og.png');
    var twImg = document.querySelector('meta[name="twitter:image"]');
    if (twImg) twImg.setAttribute('content', base + 'previews/og.png');
    $all('script[type="application/ld+json"]').forEach(function (s) {
      try {
        var data = JSON.parse(s.textContent);
        if (data && data['@type'] === 'WebApplication') {
          data.url = base;
          s.textContent = JSON.stringify(data);
        }
      } catch (e) { /* ignore */ }
    });
  }

  function renderSlots() {
    /* 연결 배너 슬롯 (AI 부수익 진단기 · 유료 템플릿 등) */
    var kit = CONFIG.paidKit || {};
    var kitSlot = document.getElementById('paid-kit-slot');
    if (kitSlot) {
      if (kit.enabled && kit.url) {
        kitSlot.hidden = false;
        kitSlot.setAttribute('data-slot-state', 'active');
        var bullets = Array.isArray(kit.bullets) && kit.bullets.length
          ? '<ul class="promo-bullets">' + kit.bullets.map(function (b) { return '<li>' + escapeHtml(b) + '</li>'; }).join('') + '</ul>'
          : '';
        kitSlot.innerHTML =
          '<aside class="promo-card promo-kit" id="paid-kit-card" aria-label="' + escapeHtml(kit.title || '연결 배너') + '">' +
            '<div class="promo-body">' +
              '<span class="promo-badge">' + escapeHtml(kit.badge || '추천') + '</span>' +
              '<h3 class="promo-title">' + escapeHtml(kit.title || '') + '</h3>' +
              '<p class="promo-desc">' + escapeHtml(kit.description || '') + '</p>' +
              bullets +
              (kit.note ? '<p class="promo-note">' + escapeHtml(kit.note) + '</p>' : '') +
            '</div>' +
            '<div class="promo-action">' +
              (kit.priceLabel ? '<p class="promo-price"><span>' + escapeHtml(kit.priceLabel) + '</span></p>' : '') +
              (kit.priceNote ? '<p class="promo-price-note">' + escapeHtml(kit.priceNote) + '</p>' : '') +
              '<a class="btn btn-primary" id="paid-kit-cta" href="' + escapeHtml(kit.url) + '" target="_blank" rel="' + escapeHtml(kit.rel || 'noopener sponsored') + '">' + escapeHtml(kit.ctaLabel || '보러 가기') + '</a>' +
            '</div>' +
          '</aside>';
      } else {
        kitSlot.hidden = true;
        kitSlot.setAttribute('data-slot-state', 'off');
        kitSlot.innerHTML = '';
      }
    }

    /* 쿠팡 파트너스 배너 슬롯 */
    var cp = CONFIG.coupangBanner || {};
    var cpSlot = document.getElementById('coupang-banner-slot');
    if (cpSlot) {
      if (cp.enabled && cp.url) {
        cpSlot.hidden = false;
        cpSlot.setAttribute('data-slot-state', 'active');
        cpSlot.innerHTML =
          '<aside class="promo-card promo-coupang" id="coupang-banner" aria-label="' + escapeHtml(cp.title || '쿠팡 파트너스 배너') + '">' +
            (cp.imageUrl ? '<img class="promo-image" src="' + escapeHtml(cp.imageUrl) + '" alt="" loading="lazy">' : '') +
            '<div class="promo-body">' +
              '<span class="promo-badge promo-badge-coupang">' + escapeHtml(cp.badge || '쿠팡 파트너스') + '</span>' +
              '<h3 class="promo-title">' + escapeHtml(cp.title || '') + '</h3>' +
              '<p class="promo-desc">' + escapeHtml(cp.description || '') + '</p>' +
              '<p class="promo-disclosure" id="coupang-disclosure">' + escapeHtml(cp.disclosure || '') + '</p>' +
            '</div>' +
            '<div class="promo-action">' +
              '<a class="btn btn-primary" id="coupang-cta" href="' + escapeHtml(cp.url) + '" target="_blank" rel="noopener sponsored">' + escapeHtml(cp.ctaLabel || '보러 가기') + '</a>' +
            '</div>' +
          '</aside>';
      } else {
        cpSlot.hidden = true;
        cpSlot.setAttribute('data-slot-state', 'off');
        cpSlot.innerHTML = '';
      }
    }

    /* 쿠팡 파트너스 중간 추천 카드 슬롯 (결과 카드 바로 아래) */
    var cm = CONFIG.coupangMidBanner || {};
    var cmSlot = document.getElementById('coupang-mid-slot');
    if (cmSlot) {
      if (cm.enabled && cm.url) {
        cmSlot.hidden = false;
        cmSlot.setAttribute('data-slot-state', 'active');
        cmSlot.innerHTML =
          '<aside class="promo-card promo-mid promo-coupang-mid" id="coupang-mid-card" aria-label="' + escapeHtml(cm.title || '쿠팡 파트너스 추천') + '">' +
            '<div class="promo-body">' +
              '<span class="promo-badge promo-badge-coupang">' + escapeHtml(cm.badge || '쿠팡 파트너스') + '</span>' +
              '<h3 class="promo-title">' + escapeHtml(cm.title || '') + '</h3>' +
              '<p class="promo-desc">' + escapeHtml(cm.description || '') + '</p>' +
              '<p class="promo-disclosure" id="coupang-mid-disclosure">' + escapeHtml(cm.disclosure || '') + '</p>' +
            '</div>' +
            '<div class="promo-action">' +
              '<a class="btn btn-primary" id="coupang-mid-cta" href="' + escapeHtml(cm.url) + '" target="_blank" rel="noopener sponsored">' + escapeHtml(cm.ctaLabel || '쿠팡에서 보기') + '</a>' +
            '</div>' +
          '</aside>';
      } else {
        cmSlot.hidden = true;
        cmSlot.setAttribute('data-slot-state', 'off');
        cmSlot.innerHTML = '';
      }
    }
  }

  /* ------------------------------------------------------------------ *
   *  초기화 / 이벤트
   * ------------------------------------------------------------------ */
  function initUI() {
    if (!document.getElementById('calc-form')) return;

    populateDueMonth();
    populateAgeMonths();
    populateLeaveMonths();

    var initial = Object.assign({}, DEFAULTS);
    var fromUrl = inputFromParams(location.search);
    if (fromUrl) initial = Object.assign({}, DEFAULTS, fromUrl);

    writeFormInput(initial);
    var pre = resolvePeriod(normalizeInput(readFormInput()), new Date());
    populateRegion(pre.regime, initial.region);

    applySiteMeta();
    renderSlots();

    var form = $('#calc-form');
    form.addEventListener('change', function () { recalc({ updateUrl: true }); });
    form.addEventListener('input', function (e) {
      if (e.target && (e.target.type === 'number')) recalc({ updateUrl: true });
    });
    form.addEventListener('submit', function (e) {
      e.preventDefault();
      recalc({ updateUrl: true });
      var result = $('#result');
      if (result && result.scrollIntoView) result.scrollIntoView({ behavior: 'smooth', block: 'start' });
      var card = $('#result-card');
      if (card) {
        card.classList.remove('flash');
        // reflow 후 애니메이션 재시작
        void card.offsetWidth;
        card.classList.add('flash');
      }
    });

    var resetBtn = $('#calc-reset');
    if (resetBtn) {
      resetBtn.addEventListener('click', function () {
        writeFormInput(DEFAULTS);
        var pre2 = resolvePeriod(normalizeInput(readFormInput()), new Date());
        populateRegion(pre2.regime, DEFAULTS.region);
        recalc({ updateUrl: true });
        showToast('입력을 처음 상태로 되돌렸어요.');
      });
    }

    /* 통상임금 빠른 선택 */
    $all('.chip[data-wage]').forEach(function (btn) {
      btn.addEventListener('click', function () {
        var wageEl = $('#wage');
        if (wageEl) wageEl.value = btn.getAttribute('data-wage');
        recalc({ updateUrl: true });
      });
    });

    /* 공유 버튼 */
    var copyBtn = $('#copy-result');
    if (copyBtn) {
      copyBtn.addEventListener('click', function () {
        var r = lastResult || calculate(readFormInput(), {});
        var text = buildShareText(r, buildShareUrl());
        copyText(text).then(function (ok) {
          showToast(ok ? '결과를 복사했어요. 맘카페·단톡방에 붙여넣어 보세요!' : '복사에 실패했어요. 결과 영역을 길게 눌러 복사해 주세요.');
        });
      });
    }
    var linkBtn = $('#copy-link');
    if (linkBtn) {
      linkBtn.addEventListener('click', function () {
        copyText(buildShareUrl()).then(function (ok) {
          showToast(ok ? '결과 링크를 복사했어요. 같은 조건으로 다시 계산할 수 있어요!' : '링크 복사에 실패했어요.');
        });
      });
    }
    var nativeBtn = $('#share-native');
    if (nativeBtn) {
      if (navigator.share) {
        nativeBtn.hidden = false;
        nativeBtn.addEventListener('click', function () {
          var r = lastResult || calculate(readFormInput(), {});
          var url = buildShareUrl();
          navigator.share({ title: document.title, text: buildShareText(r, ''), url: url }).catch(function () { /* 사용자가 취소 */ });
        });
      } else {
        nativeBtn.hidden = true;
      }
    }

    /* 첫 계산 */
    recalc({ updateUrl: false });
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', initUI);
  } else {
    initUI();
  }

  /* 테스트·확장용 공개 API */
  window.BabyCalc = {
    version: '1.0.0',
    POLICY: POLICY,
    calculate: calculate,
    regimeOf: regimeOf,
    normalizeInput: normalizeInput,
    buildShareText: buildShareText,
    paramsFromInput: paramsFromInput,
    inputFromParams: inputFromParams,
    fmtMan: fmtMan
  };
})();
