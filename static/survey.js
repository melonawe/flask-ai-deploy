(function () {
  var form = document.querySelector("form[data-survey]");
  var sets = Array.prototype.slice.call(form.querySelectorAll("fieldset.q"));
  var done = form.querySelector("[data-done]");
  var bar = form.querySelector("[data-bar]");
  var textarea = form.querySelector("textarea");
  var count = form.querySelector("[data-count]");
  var smooth = !window.matchMedia("(prefers-reduced-motion: reduce)").matches;

  function answered(set) { return !!set.querySelector("input:checked"); }

  function update() {
    var n = sets.filter(answered).length;
    done.textContent = n;
    bar.style.width = (n / sets.length * 100) + "%";
  }

  form.addEventListener("change", function (event) {
    if (event.target.type !== "radio") return;
    event.target.closest("fieldset.q").classList.remove("missing");
    update();
  });

  // 마우스나 터치로 고른 경우에만 다음 문항으로 이동한다. 키보드 조작은 방해하지 않는다.
  form.addEventListener("click", function (event) {
    if (event.target.type !== "radio" || event.detail === 0) return;
    var index = sets.indexOf(event.target.closest("fieldset.q"));
    var next = sets.slice(index + 1).filter(function (set) { return !answered(set); })[0];
    if (next) next.scrollIntoView({ behavior: smooth ? "smooth" : "auto", block: "center" });
  });

  textarea.addEventListener("input", function () { count.textContent = textarea.value.length; });

  var firstMissing = form.querySelector("fieldset.q.missing");
  if (firstMissing) firstMissing.scrollIntoView({ block: "center" });
  update();
})();
