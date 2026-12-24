const wheel = document.getElementById("wheel");
const spinBtn = document.getElementById("spinBtn");
const result = document.getElementById("result");

const options = [
  { text: "三明治", color: "#ff6b6b" },
  { text: "拉面", color: "#20b2aa" },
  { text: "炒饭", color: "#4ecdc4" },
  { text: "汉堡", color: "#f4a261" },
  { text: "沙拉", color: "#6a0572" },
  { text: "饺子", color: "#118ab2" }
];

const seg = 360 / options.length;

// 1. 生成扇形背景
const gradient = options
  .map((item, i) => {
    const start = i * seg;
    const end = (i + 1) * seg;
    return `${item.color} ${start}deg ${end}deg`;
  })
  .join(", ");

wheel.style.background = `conic-gradient(${gradient})`;

// 2. 生成每个扇区的文字
options.forEach((item, i) => {
  const label = document.createElement("span");
  label.className = "label";
  label.textContent = item.text;

  const centerAngle = i * seg + seg / 2;

  // 先移到圆心，再旋转到扇区中间，向外平移，最后反向旋转让文字保持直立
  label.style.transform =
    `translate(-50%, -50%) ` +
    `rotate(${centerAngle}deg) ` +
    `translateY(-115px) ` +
    `rotate(-${centerAngle}deg)`;

  wheel.appendChild(label);
});

// 3. 旋转逻辑
let currentRotation = 0;
let isSpinning = false;

spinBtn.addEventListener("click", () => {
  if (isSpinning) return;

  isSpinning = true;
  spinBtn.disabled = true;
  result.textContent = "转盘旋转中...";

  const targetIndex = Math.floor(Math.random() * options.length);
  const targetCenterAngle = targetIndex * seg + seg / 2;

  const currentMod = ((currentRotation % 360) + 360) % 360;
  const delta = (360 - targetCenterAngle - currentMod + 360) % 360;

  // 多转几圈更自然
  const extraTurns = 360 * (5 + Math.floor(Math.random() * 2));
  currentRotation += extraTurns + delta;

  wheel.style.transform = `rotate(${currentRotation}deg)`;

  setTimeout(() => {
    result.textContent = `今天的午餐是：${options[targetIndex].text}！`;
    isSpinning = false;
    spinBtn.disabled = false;
  }, 4000);
});