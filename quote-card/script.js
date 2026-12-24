const statusEl = document.getElementById("status");
const quoteTextEl = document.getElementById("quoteText");
const quoteFromEl = document.getElementById("quoteFrom");
const fetchBtn = document.getElementById("fetchBtn");
const favoriteBtn = document.getElementById("favoriteBtn");
const copyBtn = document.getElementById("copyBtn");

const favoriteListEl = document.getElementById("favoriteList");
const emptyTipEl = document.getElementById("emptyTip");

let currentQuote = {
  text: "点击下方按钮，获取一条新的灵感。",
  from: "准备就绪"
};

let favorites = JSON.parse(localStorage.getItem("quoteFavorites") || "[]");

const fallbackQuotes = [
  { text: "代码是写给人看的，只是顺便让机器能执行。", from: "本地备用" },
  { text: "先让它跑起来，再让它跑得更好。", from: "本地备用" },
  { text: "简单是可靠的前提。", from: "本地备用" }
];

function saveFavorites() {
  localStorage.setItem("quoteFavorites", JSON.stringify(favorites));
}

function renderFavorites() {
  favoriteListEl.innerHTML = "";
  emptyTipEl.style.display = favorites.length === 0 ? "block" : "none";

  favorites.forEach((item, index) => {
    const li = document.createElement("li");
    li.className = "favorite-item";

    const p = document.createElement("p");
    p.textContent = item.text;

    const footer = document.createElement("footer");
    const from = document.createElement("span");
    from.textContent = `— ${item.from}`;

    const delBtn = document.createElement("button");
    delBtn.className = "del-btn";
    delBtn.textContent = "删除";
    delBtn.addEventListener("click", () => {
      favorites.splice(index, 1);
      saveFavorites();
      renderFavorites();
    });

    footer.appendChild(from);
    footer.appendChild(delBtn);
    li.appendChild(p);
    li.appendChild(footer);
    favoriteListEl.appendChild(li);
  });
}

function renderCurrentQuote() {
  quoteTextEl.textContent = currentQuote.text;
  quoteFromEl.textContent = `— ${currentQuote.from}`;
}

async function fetchQuote() {
  fetchBtn.disabled = true;
  statusEl.textContent = "正在获取灵感...";

  try {
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), 5000);

    const response = await fetch("https://v1.hitokoto.cn/?encode=json", {
      signal: controller.signal
    });
    clearTimeout(timer);

    if (!response.ok) throw new Error("请求失败");

    const data = await response.json();
    currentQuote = {
      text: data.hitokoto || fallbackQuotes[0].text,
      from: data.from || data.from_who || "网络句子"
    };
    statusEl.textContent = "获取成功";
  } catch (error) {
    const random = fallbackQuotes[Math.floor(Math.random() * fallbackQuotes.length)];
    currentQuote = random;
    statusEl.textContent = "网络暂不可用，已使用本地备用句子";
  } finally {
    renderCurrentQuote();
    fetchBtn.disabled = false;
  }
}

fetchBtn.addEventListener("click", fetchQuote);

favoriteBtn.addEventListener("click", () => {
  if (!currentQuote.text) return;

  const exists = favorites.some((item) => item.text === currentQuote.text);
  if (exists) {
    statusEl.textContent = "这条已经收藏过了";
    return;
  }

  favorites.push({ ...currentQuote });
  saveFavorites();
  renderFavorites();
  statusEl.textContent = "已收藏";
});

copyBtn.addEventListener("click", async () => {
  try {
    await navigator.clipboard.writeText(`${currentQuote.text} — ${currentQuote.from}`);
    statusEl.textContent = "已复制到剪贴板";
  } catch {
    statusEl.textContent = "复制失败，请手动选择文本";
  }
});

renderCurrentQuote();
renderFavorites();