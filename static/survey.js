(function () {
  var form = document.querySelector("form[data-survey]");
  if (!form) return;

  var toArray = function (list) { return Array.prototype.slice.call(list); };
  var pages = toArray(form.querySelectorAll("[data-page]"));
  var sets = toArray(form.querySelectorAll("fieldset.q"));
  var progress = form.querySelector(".progress");
  var stepLabel = form.querySelector("[data-step-label]");
  var done = form.querySelector("[data-done]");
  var bar = form.querySelector("[data-bar]");
  var kbd = form.querySelector("[data-kbd]");
  var prev = form.querySelector("[data-prev]");
  var next = form.querySelector("[data-next]");
  var submit = form.querySelector("[data-submit]");
  var submitText = submit.textContent;
  var textarea = form.querySelector("textarea");
  var count = form.querySelector("[data-count]");
  var smooth = !window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  var current = 0;

  // 숨은 페이지의 required 입력 때문에 브라우저 검사가 막히지 않도록 직접 검사한다.
  form.noValidate = true;

  function answered(set) { return !!set.querySelector("input:checked"); }
  function pageOf(el) { return pages.indexOf(el.closest("[data-page]")); }
  function setsIn(page) { return toArray(page.querySelectorAll("fieldset.q")); }
  function unansweredIn(page) { return setsIn(page).filter(function (set) { return !answered(set); }); }
  function radiosOf(set) { return toArray(set.querySelectorAll("input[type=radio]")); }
  function scrollToEl(el, block) { el.scrollIntoView({ behavior: smooth ? "smooth" : "auto", block: block || "center" }); }

  function update() {
    var n = sets.filter(answered).length;
    done.textContent = n;
    bar.style.width = (n / sets.length * 100) + "%";
  }

  function show(index, options) {
    options = options || {};
    current = Math.max(0, Math.min(index, pages.length - 1));
    pages.forEach(function (page, i) { page.classList.toggle("current", i === current); });

    var page = pages[current];
    var isIntro = page.hasAttribute("data-intro");
    var isLast = current === pages.length - 1;
    progress.hidden = isIntro;
    next.parentNode.hidden = isIntro;
    stepLabel.textContent = page.getAttribute("data-step") || "";
    prev.hidden = current <= 1;
    next.hidden = isLast;
    submit.hidden = !isLast;

    var first = setsIn(page)[0];
    var keys = first ? radiosOf(first).length : 0;
    kbd.hidden = !keys;
    if (keys) kbd.textContent = "숫자 키 1~" + keys + "로도 고를 수 있어요";

    if (options.push) history.pushState({ page: current }, "");
    if (options.focus !== false) {
      window.scrollTo(0, Math.max(0, form.getBoundingClientRect().top + window.scrollY - 8));
      page.focus({ preventScroll: true });
    }
  }

  function markMissing(list) {
    list.forEach(function (set) { set.classList.add("missing"); });
    if (list.length) {
      scrollToEl(list[0]);
      var radios = radiosOf(list[0]);
      if (radios.length) radios[0].focus({ preventScroll: true });
    }
  }

  // 다음 미응답 문항으로 이동하거나, 페이지를 다 풀었으면 '다음' 버튼을 보여 준다.
  function advanceFrom(set, moveFocus) {
    var page = pages[current];
    var after = setsIn(page).slice(setsIn(page).indexOf(set) + 1);
    var target = after.filter(function (s) { return !answered(s); })[0] || unansweredIn(page)[0];
    if (target) {
      scrollToEl(target);
      if (moveFocus) radiosOf(target)[0].focus({ preventScroll: true });
    } else {
      scrollToEl(next.hidden ? submit : next, "end");
    }
  }

  form.querySelector("[data-start]").addEventListener("click", function (event) {
    event.preventDefault();
    show(current + 1, { push: true });
  });

  next.addEventListener("click", function () {
    var missing = unansweredIn(pages[current]);
    if (missing.length) return markMissing(missing);
    show(current + 1, { push: true });
  });

  prev.addEventListener("click", function () { show(current - 1, { push: true }); });

  window.addEventListener("popstate", function (event) {
    show(event.state && typeof event.state.page === "number" ? event.state.page : 0);
  });

  form.addEventListener("change", function (event) {
    if (event.target.type !== "radio") return;
    event.target.closest("fieldset.q").classList.remove("missing");
    update();
  });

  // 마우스나 터치로 고른 경우 다음 문항으로 스크롤한다. 키보드 조작(detail 0)은 방해하지 않는다.
  form.addEventListener("click", function (event) {
    if (event.target.type !== "radio" || event.detail === 0) return;
    advanceFrom(event.target.closest("fieldset.q"), false);
  });

  // 숫자 키로 답하기: 포커스가 있는 문항, 없으면 현재 페이지의 첫 미응답 문항에 답한다.
  document.addEventListener("keydown", function (event) {
    if (event.ctrlKey || event.metaKey || event.altKey || !/^[1-9]$/.test(event.key)) return;
    var tag = event.target.tagName;
    if (tag === "TEXTAREA" || tag === "SELECT" || (tag === "INPUT" && event.target.type !== "radio" && event.target.type !== "checkbox")) return;
    var page = pages[current];
    var active = document.activeElement && document.activeElement.closest && document.activeElement.closest("fieldset.q");
    var set = active && page.contains(active) ? active : unansweredIn(page)[0];
    if (!set) return;
    var radios = radiosOf(set);
    var choice = radios[Number(event.key) - 1];
    if (!choice) return;
    event.preventDefault();
    choice.checked = true;
    choice.focus({ preventScroll: true });
    choice.dispatchEvent(new Event("change", { bubbles: true }));
    advanceFrom(set, true);
  });

  form.addEventListener("submit", function (event) {
    var missing = sets.filter(function (set) { return !answered(set); });
    if (missing.length) {
      event.preventDefault();
      show(pageOf(missing[0]), { push: true, focus: false });
      markMissing(missing.filter(function (set) { return pageOf(set) === current; }));
      return;
    }
    // 감정 분석 모델이 도는 동안 기다리는 중임을 보여 준다.
    submit.disabled = true;
    submit.classList.add("loading");
    submit.innerHTML = '<span class="spinner" aria-hidden="true"></span>분석하는 중…';
  });

  // 결과 화면에서 뒤로 가기로 돌아왔을 때 버튼을 원래대로 돌린다.
  window.addEventListener("pageshow", function () {
    submit.disabled = false;
    submit.classList.remove("loading");
    submit.textContent = submitText;
  });

  textarea.addEventListener("input", function () { count.textContent = textarea.value.length; });

  // 첫 화면: 서버가 미응답 문항을 표시했다면 그 페이지로, 아니면 시작 화면으로.
  var firstMissing = form.querySelector("fieldset.q.missing");
  var start = firstMissing ? pageOf(firstMissing) : sets.some(answered) ? 1 : 0;
  history.replaceState({ page: start }, "");
  show(start, { focus: false });
  if (firstMissing) firstMissing.scrollIntoView({ block: "center" });
  update();
})();
