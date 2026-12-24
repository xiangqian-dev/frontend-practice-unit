const wheel = document.getElementById("wheel");
const spinBtn = document.getElementById("spinBtn");
const result = document.getElementById("result");

const optionInput = document.getElementById("optionInput");
const addOptionBtn = document.getElementById("addOptionBtn");
const optionList = document.getElementById("optionList");

const palette = [
  "#ff6b6b", "#20b2aa", "#4ecdc4", "#f4a261",
  "#6a0572", "#118ab2", "#e76f51", "#2a9d8f"
];

const defaultOptions = [
  { text: "三明治", color: "#ff6b6b" },
  { text: "拉面", color: "#20b2aa" },
  { text: "炒饭", color: "#4ecdc4" },
  { text: "汉堡", color: "#f4a261" },
  { text: "沙拉", color: "#6a0572" },
  { text: "饺子", color: "#118ab2" }
];

let options =
  JSON.parse(localStorage.getItem("lunchOptions") || "null") ||
  defaultOptions;

let currentRotation = 0;
let isSpinning = false;

function saveOptions() {
  localStorage.setItem("lunchOptions", JSON.stringify(options));
}

function renderWheel() {
  wheel.innerHTML = "";
  wheel.style.transition = "none";
  wheel.style.transform = "rotate(0deg)";
  currentRotation = 0;

  const seg = 360 / options.length;

  const gradient = options
    .map((item, i) => {
      const start = i * seg;
      const end = (i + 1) * seg;
      return `${item.color} ${start}deg ${end}deg`;
    })
    .join(", ");

  wheel.style.background = `conic-gradient(${gradient})`;

  options.forEach((item, i) => {
    const label = document.createElement("span");
    label.className = "label";
    label.textContent = item.text;

    const centerAngle = i * seg + seg / 2;
    const radius = options.length > 8 ? 125 : 115;

    label.style.transform =
      `translate(-50%, -50%) ` +
      `rotate(${centerAngle}deg) ` +
      `translateY(-${radius}px) ` +
      `rotate(-${centerAngle}deg)`;

    label.style.fontSize = options.length > 8 ? "13px" : "16px";

    wheel.appendChild(label);
  });

  wheel.offsetHeight;
  wheel.style.transition =
    "transform 4s cubic-bezier(0.17, 0.67, 0.12, 0.99)";
}

function renderOptionList() {
  optionList.innerHTML = "";

  options.forEach((item, index) => {
    const li = document.createElement("li");
    li.className = "option-item";

    const left = document.createElement("div");
    left.className = "option-left";

    const dot = document.createElement("span");
    dot.className = "color-dot";
    dot.style.backgroundColor = item.color;

    const text = document.createElement("span");
    text.textContent = item.text;

    left.appendChild(dot);
    left.appendChild(text);

    const delBtn = document.createElement("button");
    delBtn.className = "del-option-btn";
    delBtn.textContent = "删除";
    delBtn.addEventListener("click", () => {
      if (isSpinning) return;

      if (options.length <= 2) {
        alert("至少保留 2 个午餐选项");
        return;
      }

      options.splice(index, 1);
      saveOptions();
      renderAll();
    });

    li.appendChild(left);
    li.appendChild(delBtn);
    optionList.appendChild(li);
  });
}

function renderAll() {
  renderWheel();
  renderOptionList();
  result.textContent = "点击按钮，看看今天吃什么";
}

addOptionBtn.addEventListener("click", () => {
  if (isSpinning) return;

  const text = optionInput.value.trim();

  if (text === "") {
    alert("请输入午餐选项");
    return;
  }

  if (options.some((item) => item.text === text)) {
    alert("这个选项已经存在了");
    return;
  }

  if (options.length >= 12) {
    alert("最多支持 12 个选项");
    return;
  }

  options.push({
    text: text,
    color: palette[options.length % palette.length]
  });

  optionInput.value = "";
  saveOptions();
  renderAll();
});

optionInput.addEventListener("keydown", (event) => {
  if (event.key === "Enter") {
    addOptionBtn.click();
  }
});

spinBtn.addEventListener("click", () => {
  if (isSpinning || options.length === 0) return;

  isSpinning = true;
  spinBtn.disabled = true;
  result.textContent = "转盘旋转中...";

  const seg = 360 / options.length;
  const targetIndex = Math.floor(Math.random() * options.length);
  const targetCenterAngle = targetIndex * seg + seg / 2;

  const currentMod = ((currentRotation % 360) + 360) % 360;
  const delta = (360 - targetCenterAngle - currentMod + 360) % 360;

  const extraTurns = 360 * (5 + Math.floor(Math.random() * 2));
  currentRotation += extraTurns + delta;

  wheel.style.transform = `rotate(${currentRotation}deg)`;

  setTimeout(() => {
    result.textContent = `今天的午餐是：${options[targetIndex].text}！`;
    isSpinning = false;
    spinBtn.disabled = false;
  }, 4000);
});

renderAll();