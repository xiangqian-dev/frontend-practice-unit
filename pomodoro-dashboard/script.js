const ringProgress = document.getElementById("ringProgress");
const timeText = document.getElementById("timeText");
const modeLabel = document.getElementById("modeLabel");
const startPauseBtn = document.getElementById("startPauseBtn");
const resetBtn = document.getElementById("resetBtn");
const skipBtn = document.getElementById("skipBtn");

const modeTabs = document.querySelectorAll(".mode-tab");
const focusInput = document.getElementById("focusInput");
const shortInput = document.getElementById("shortInput");
const longInput = document.getElementById("longInput");
const saveSettingsBtn = document.getElementById("saveSettingsBtn");

const sessionCountEl = document.getElementById("sessionCount");
const focusMinutesEl = document.getElementById("focusMinutes");
const resetStatsBtn = document.getElementById("resetStatsBtn");

const RADIUS = 130;
const CIRCUMFERENCE = 2 * Math.PI * RADIUS;
ringProgress.style.strokeDasharray = String(CIRCUMFERENCE);

const modeNames = {
  focus: "专注时间",
  short: "短休息",
  long: "长休息"
};

// 读取设置
let settings = JSON.parse(localStorage.getItem("pomodoroSettings") || "null") || {
  focus: 25,
  short: 5,
  long: 15
};

// 读取今日统计，日期变了就自动清零
const today = new Date().toISOString().slice(0, 10);
let stats = JSON.parse(localStorage.getItem("pomodoroStats") || "null") || {
  date: today,
  sessions: 0,
  minutes: 0
};
if (stats.date !== today) {
  stats = { date: today, sessions: 0, minutes: 0 };
}

let currentMode = "focus";
let totalSeconds = settings[currentMode] * 60;
let remainingSeconds = totalSeconds;
let timerId = null;
let endTime = null;
let isRunning = false;

function saveSettings() {
  localStorage.setItem("pomodoroSettings", JSON.stringify(settings));
}

function saveStats() {
  localStorage.setItem("pomodoroStats", JSON.stringify(stats));
}

function formatTime(sec) {
  const m = Math.floor(sec / 60);
  const s = sec % 60;
  return `${String(m).padStart(2, "0")}:${String(s).padStart(2, "0")}`;
}

function updateDisplay() {
  timeText.textContent = formatTime(remainingSeconds);
  modeLabel.textContent = modeNames[currentMode];

  const ratio = totalSeconds === 0 ? 0 : remainingSeconds / totalSeconds;
  const offset = CIRCUMFERENCE * (1 - ratio);
  ringProgress.style.strokeDashoffset = String(offset);

  startPauseBtn.textContent = isRunning ? "暂停" : "开始";
  document.body.dataset.mode = currentMode;

  modeTabs.forEach((tab) => {
    tab.classList.toggle("active", tab.dataset.mode === currentMode);
  });

  sessionCountEl.textContent = stats.sessions;
  focusMinutesEl.textContent = stats.minutes;
}

// 用 Web Audio 生成提示音
function playBeep() {
  try {
    const ctx = new (window.AudioContext || window.webkitAudioContext)();
    [0, 0.22].forEach((delay) => {
      const osc = ctx.createOscillator();
      const gain = ctx.createGain();
      osc.type = "sine";
      osc.frequency.value = 880;
      gain.gain.setValueAtTime(0.18, ctx.currentTime + delay);
      gain.gain.exponentialRampToValueAtTime(0.001, ctx.currentTime + delay + 0.18);
      osc.connect(gain);
      gain.connect(ctx.destination);
      osc.start(ctx.currentTime + delay);
      osc.stop(ctx.currentTime + delay + 0.2);
    });
  } catch {
    // 浏览器不支持时忽略
  }
}

function stopTimer() {
  if (timerId) {
    clearInterval(timerId);
    timerId = null;
  }
  isRunning = false;
  endTime = null;
}

function setMode(mode, autoStart = false) {
  stopTimer();
  currentMode = mode;
  totalSeconds = settings[currentMode] * 60;
  remainingSeconds = totalSeconds;
  updateDisplay();

  if (autoStart) startTimer();
}

function completeSession() {
  stopTimer();
  remainingSeconds = 0;
  updateDisplay();
  playBeep();

  if (currentMode === "focus") {
    stats.sessions += 1;
    stats.minutes += settings.focus;
    saveStats();
  }

  // 自动切到下一个休息/专注模式，但不自动开始，避免吓到用户
  if (currentMode === "focus") {
    const nextMode = stats.sessions > 0 && stats.sessions % 4 === 0 ? "long" : "short";
    setTimeout(() => setMode(nextMode, false), 400);
  } else {
    setTimeout(() => setMode("focus", false), 400);
  }
}

function tick() {
  if (!endTime) return;
  const left = Math.max(0, Math.round((endTime - Date.now()) / 1000));
  remainingSeconds = left;
  updateDisplay();

  if (left <= 0) {
    completeSession();
  }
}

function startTimer() {
  if (isRunning) return;
  if (remainingSeconds <= 0) remainingSeconds = totalSeconds;

  isRunning = true;
  endTime = Date.now() + remainingSeconds * 1000;
  timerId = setInterval(tick, 250);
  updateDisplay();
}

function pauseTimer() {
  if (!isRunning) return;
  if (endTime) {
    remainingSeconds = Math.max(0, Math.round((endTime - Date.now()) / 1000));
  }
  stopTimer();
  updateDisplay();
}

startPauseBtn.addEventListener("click", () => {
  if (isRunning) pauseTimer();
  else startTimer();
});

resetBtn.addEventListener("click", () => {
  stopTimer();
  remainingSeconds = totalSeconds;
  updateDisplay();
});

skipBtn.addEventListener("click", () => {
  stopTimer();
  if (currentMode === "focus") {
    const nextMode = stats.sessions > 0 && (stats.sessions + 1) % 4 === 0 ? "long" : "short";
    setMode(nextMode, false);
  } else {
    setMode("focus", false);
  }
});

modeTabs.forEach((tab) => {
  tab.addEventListener("click", () => {
    if (isRunning) {
      if (!confirm("计时正在进行，切换模式会停止当前计时，继续吗？")) return;
    }
    setMode(tab.dataset.mode, false);
  });
});

saveSettingsBtn.addEventListener("click", () => {
  const focus = Math.min(120, Math.max(1, Number(focusInput.value) || 25));
  const short = Math.min(60, Math.max(1, Number(shortInput.value) || 5));
  const long = Math.min(60, Math.max(1, Number(longInput.value) || 15));

  settings = { focus, short, long };
  focusInput.value = focus;
  shortInput.value = short;
  longInput.value = long;
  saveSettings();

  if (!isRunning) {
    totalSeconds = settings[currentMode] * 60;
    remainingSeconds = totalSeconds;
  }
  updateDisplay();
});

resetStatsBtn.addEventListener("click", () => {
  if (!confirm("确定要清零今日统计吗？")) return;
  stats = { date: today, sessions: 0, minutes: 0 };
  saveStats();
  updateDisplay();
});

// 初始化
focusInput.value = settings.focus;
shortInput.value = settings.short;
longInput.value = settings.long;
setMode("focus", false);