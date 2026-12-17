const display = document.getElementById("display");
const keys = document.getElementById("keys");

let expression = "";
const operators = ["+", "-", "*", "/"];

function updateDisplay() {
  const text = expression || "0";
  // 只改显示文本，不改 expression 本身
  display.textContent = text.replace(/\*/g, "×").replace(/\//g, "÷");
}

keys.addEventListener("click", (event) => {
  const btn = event.target.closest("button");
  if (!btn) return;

  const key = btn.dataset.key;

  if (key === "C") {
    expression = "";
  } else if (key === "back") {
    if (expression === "错误" || expression === "不能除以 0") {
      expression = "";
    } else {
      expression = expression.slice(0, -1);
    }
  } else if (key === "=") {
    // 空表达式、错误提示、或以运算符结尾时不计算
    if (
      expression === "" ||
      expression === "错误" ||
      expression === "不能除以 0" ||
      operators.includes(expression.slice(-1))
    ) {
      updateDisplay();
      return;
    }

    try {
      const result = Function(`"use strict"; return (${expression})`)();
      if (!Number.isFinite(result)) {
        expression = "不能除以 0";
      } else {
        expression = String(Number(result.toFixed(10)));
      }
    } catch {
      expression = "错误";
    }
  } else {
    if (expression === "错误" || expression === "不能除以 0") {
      expression = "";
    }

    if (
      operators.includes(key) &&
      operators.includes(expression.slice(-1))
    ) {
      expression = expression.slice(0, -1) + key;
    } else {
      expression += key;
    }
  }

  updateDisplay();
});

// 键盘输入支持
document.addEventListener("keydown", (event) => {
  const keyMap = {
    Enter: "=",
    Backspace: "back",
    Escape: "C",
    x: "*",
    X: "*"
  };

  const key = keyMap[event.key] || event.key;
  const isAllowed =
    (key.length === 1 && "0123456789.+-*/".includes(key)) ||
    ["=", "back", "C"].includes(key);

  if (!isAllowed) return;

  event.preventDefault();
  const btn = document.querySelector(`button[data-key="${key}"]`);
  if (btn) btn.click();
});