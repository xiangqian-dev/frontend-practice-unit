const todoInput = document.getElementById("todoInput");
const addBtn = document.getElementById("addBtn");
const todoList = document.getElementById("todoList");
const emptyTip = document.getElementById("emptyTip");

let todos = JSON.parse(localStorage.getItem("myTodos") || "[]");

function saveTodos() {
  localStorage.setItem("myTodos", JSON.stringify(todos));
}

function renderTodos() {
  todoList.innerHTML = "";

  emptyTip.style.display = todos.length === 0 ? "block" : "none";

  todos.forEach((item, index) => {
    const li = document.createElement("li");

    const span = document.createElement("span");
    span.textContent = item.text;
    if (item.done) li.classList.add("done");
    span.addEventListener("click", () => {
      todos[index].done = !todos[index].done;
      saveTodos();
      renderTodos();
    });

    const delBtn = document.createElement("button");
    delBtn.textContent = "删除";
    delBtn.addEventListener("click", () => {
      todos.splice(index, 1);
      saveTodos();
      renderTodos();
    });

    li.appendChild(span);
    li.appendChild(delBtn);
    todoList.appendChild(li);
  });
}

function addTodo() {
  const text = todoInput.value.trim();
  if (text === "") {
    alert("请输入任务内容");
    return;
  }

  todos.push({ text: text, done: false });
  todoInput.value = "";
  saveTodos();
  renderTodos();
}

addBtn.addEventListener("click", addTodo);

todoInput.addEventListener("keydown", (event) => {
  if (event.key === "Enter") {
    addTodo();
  }
});

renderTodos();
const navLinks = document.querySelectorAll(".nav-links a");
const sections = document.querySelectorAll(".page-section");

function switchPage(targetId) {
  navLinks.forEach((item) => {
    item.classList.toggle("active", item.getAttribute("href") === `#${targetId}`);
  });

  sections.forEach((section) => {
    section.classList.toggle("active", section.id === targetId);
  });
}

navLinks.forEach((link) => {
  link.addEventListener("click", (event) => {
    event.preventDefault();
    const targetId = link.getAttribute("href").slice(1);
    switchPage(targetId);
    history.replaceState(null, "", `#${targetId}`); // 地址栏记录当前页
  });
});

// 页面加载时根据地址栏 hash 恢复页面
const initialHash = location.hash.slice(1) || "page-home";
switchPage(initialHash);
const noteInput = document.getElementById("noteInput");
const noteAddBtn = document.getElementById("noteAddBtn");
const noteList = document.getElementById("noteList");
const noteEmptyTip = document.getElementById("noteEmptyTip");

let notes = JSON.parse(localStorage.getItem("myNotes") || "[]");

function saveNotes() {
  localStorage.setItem("myNotes", JSON.stringify(notes));
}

function renderNotes() {
  noteList.innerHTML = "";
  noteEmptyTip.style.display = notes.length === 0 ? "block" : "none";

  notes.forEach((note, index) => {
    const li = document.createElement("li");

    const span = document.createElement("span");
    span.textContent = note;

    const delBtn = document.createElement("button");
    delBtn.textContent = "删除";
    delBtn.addEventListener("click", () => {
      notes.splice(index, 1);
      saveNotes();
      renderNotes();
    });

    li.appendChild(span);
    li.appendChild(delBtn);
    noteList.appendChild(li);
  });
}

function addNote() {
  const text = noteInput.value.trim();
  if (text === "") {
    alert("请输入笔记内容");
    return;
  }

  notes.push(text);
  noteInput.value = "";
  saveNotes();
  renderNotes();
}

noteAddBtn.addEventListener("click", addNote);

noteInput.addEventListener("keydown", (event) => {
  if (event.key === "Enter") {
    addNote();
  }
});

renderNotes();