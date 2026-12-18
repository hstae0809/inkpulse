/* InkPulse Authentication Page Logic (externalized for strict CSP script-src 'self') */

const savedTheme = localStorage.getItem("inkpulse-theme") || "light";
document.documentElement.setAttribute("data-theme", savedTheme);

let mode = "login";
const tabLogin = document.getElementById("tabLogin");
const tabRegister = document.getElementById("tabRegister");
const authForm = document.getElementById("authForm");
const usernameInput = document.getElementById("usernameInput");
const passwordInput = document.getElementById("passwordInput");
const authError = document.getElementById("authError");
const authSubmitBtn = document.getElementById("authSubmitBtn");

function setMode(nextMode) {
  mode = nextMode;
  tabLogin.classList.toggle("active", mode === "login");
  tabRegister.classList.toggle("active", mode === "register");
  authSubmitBtn.textContent = mode === "login" ? "로그인" : "회원가입 후 내 작업실 열기";
  passwordInput.autocomplete = mode === "login" ? "current-password" : "new-password";
  passwordInput.minLength = mode === "login" ? 4 : 8;
  passwordInput.placeholder =
    mode === "login"
      ? "비밀번호를 입력하세요"
      : "비밀번호 (8자 이상, 영문+숫자 포함)";
  authError.classList.add("hidden");
}

tabLogin.addEventListener("click", () => setMode("login"));
tabRegister.addEventListener("click", () => setMode("register"));

authForm.addEventListener("submit", async (e) => {
  e.preventDefault();
  authError.classList.add("hidden");
  authSubmitBtn.disabled = true;

  const endpoint = mode === "login" ? "/api/auth/login" : "/api/auth/register";
  try {
    const res = await fetch(endpoint, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        username: usernameInput.value.trim(),
        password: passwordInput.value,
      }),
    });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) {
      authError.textContent = data.error || "요청을 처리하지 못했습니다.";
      authError.classList.remove("hidden");
      authSubmitBtn.disabled = false;
      return;
    }
    window.location.href = data.workspace_url || "/";
  } catch (err) {
    authError.textContent = "서버와 연결할 수 없습니다.";
    authError.classList.remove("hidden");
    authSubmitBtn.disabled = false;
  }
});
