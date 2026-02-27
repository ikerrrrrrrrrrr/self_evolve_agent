(function () {
    "use strict";
  
    const cfg = (typeof window !== "undefined" && window.API_BASE) || "http://localhost:8000";
  
    function api(path, options = {}) {
      const url = cfg.replace(/\/$/, "") + path;
      return fetch(url, { ...options, headers: { "Content-Type": "application/json", ...options.headers } }).then((r) => {
        if (!r.ok) throw new Error(r.status + " " + r.statusText);
        return r.json();
      });
    }
  
    function showStatus() {
      api("/status")
        .then((data) => {
          document.getElementById("status-pending").textContent = data.pending_tasks ?? 0;
          document.getElementById("status-file").textContent = data.incoming_file || "-";
          document.getElementById("status-memories").textContent = data.memories_exists ? "有" : "无";
        })
        .catch((e) => {
          document.getElementById("status-pending").textContent = "-";
          document.getElementById("status-file").textContent = "请求失败: " + e.message;
        });
    }
  
    function submitTask() {
      const textarea = document.getElementById("task-text");
      const text = (textarea && textarea.value || "").trim();
      if (!text) {
        alert("请输入任务内容");
        return;
      }
      api("/task", { method: "POST", body: JSON.stringify({ text }) })
        .then((data) => {
          if (data.ok) {
            textarea.value = "";
            showStatus();
            alert("已入队");
          } else {
            alert("提交失败");
          }
        })
        .catch((e) => alert("提交失败: " + e.message));
    }
  
    function buildDateList(daysBack) {
      daysBack = daysBack || 60;
      var list = document.getElementById("memories-date-list");
      if (!list) return;
      list.innerHTML = "";
      var today = new Date();
      for (var i = 0; i < daysBack; i++) {
        var d = new Date(today);
        d.setDate(d.getDate() - i);
        var y = d.getFullYear();
        var m = String(d.getMonth() + 1).padStart(2, "0");
        var day = String(d.getDate()).padStart(2, "0");
        var dateStr = y + "-" + m + "-" + day;
        var li = document.createElement("li");
        li.textContent = dateStr;
        li.dataset.date = dateStr;
        li.addEventListener("click", function () {
          var el = this;
          var dates = list.querySelectorAll("li");
          dates.forEach(function (node) { node.classList.remove("active"); });
          el.classList.add("active");
          loadMemoriesByDate(el.dataset.date);
        });
        list.appendChild(li);
      }
    }

    function setMemoriesOut(text, isPlaceholder) {
      var out = document.getElementById("memories-out");
      if (!out) return;
      out.textContent = text || "";
      out.classList.toggle("placeholder", !!isPlaceholder);
    }

    function loadMemoriesByDate(date) {
      setMemoriesOut("加载中…", false);
      api("/memories?date=" + encodeURIComponent(date))
        .then(function (data) {
          if (data.content != null) {
            setMemoriesOut(data.content, false);
          } else {
            setMemoriesOut(data.hint || JSON.stringify(data), false);
          }
        })
        .catch(function (e) {
          setMemoriesOut("请求失败: " + e.message, false);
        });
    }

    function loadDebugLlm() {
      var out = document.getElementById("debug-llm-out");
      if (!out) return;
      out.innerHTML = "<pre>加载中…</pre>";
      api("/debug/llm")
        .then(function (data) {
          if (!data.turns || data.turns.length === 0) {
            out.innerHTML = "<pre class=\"placeholder\">暂无最近运行记录，或尚未执行过任务。</pre>";
            return;
          }
          var html = "";
          if (data.user_input) {
            html += "<div class=\"debug-llm-turn\"><h4>用户输入</h4><div class=\"debug-llm-block\"><pre>" + escapeHtml(data.user_input) + "</pre></div></div>";
          }
          data.turns.forEach(function (t, i) {
            html += "<div class=\"debug-llm-turn\">";
            html += "<h4>轮 " + (t.round != null ? t.round : i + 1) + "</h4>";
            html += "<div class=\"debug-llm-label\">输入（提示词）</div><div class=\"debug-llm-block\"><pre>" + escapeHtml(t.input || "") + "</pre></div>";
            html += "<div class=\"debug-llm-label\">输出（content）</div><div class=\"debug-llm-block\"><pre>" + escapeHtml(t.output_content || "") + "</pre></div>";
            if (t.output_reasoning) {
              html += "<div class=\"debug-llm-label\">输出（thinking/reasoning）</div><div class=\"debug-llm-block\"><pre>" + escapeHtml(t.output_reasoning) + "</pre></div>";
            }
            html += "</div>";
          });
          out.innerHTML = html;
        })
        .catch(function (e) {
          out.innerHTML = "<pre class=\"placeholder\">请求失败: " + escapeHtml(e.message) + "</pre>";
        });
    }
    function escapeHtml(s) {
      if (s == null) return "";
      var div = document.createElement("div");
      div.textContent = s;
      return div.innerHTML;
    }

    function searchMemories() {
      var queryInput = document.getElementById("memories-query");
      var q = queryInput && queryInput.value ? queryInput.value.trim() : "";
      if (!q) {
        setMemoriesOut("请输入关键词", true);
        return;
      }
      var list = document.getElementById("memories-date-list");
      if (list) {
        var dates = list.querySelectorAll("li");
        dates.forEach(function (node) { node.classList.remove("active"); });
      }
      setMemoriesOut("加载中…", false);
      api("/memories?q=" + encodeURIComponent(q) + "&k=8")
        .then(function (data) {
          if (data.content != null) {
            setMemoriesOut(data.content, false);
          } else {
            setMemoriesOut(data.hint || JSON.stringify(data), false);
          }
        })
        .catch(function (e) {
          setMemoriesOut("请求失败: " + e.message, false);
        });
    }

    window.addEventListener("DOMContentLoaded", function () {
      showStatus();
      var btnRefresh = document.getElementById("btn-refresh");
      if (btnRefresh) btnRefresh.addEventListener("click", showStatus);
      var btnSubmit = document.getElementById("btn-submit");
      if (btnSubmit) btnSubmit.addEventListener("click", submitTask);

      buildDateList(60);
      var btnDebugLlm = document.getElementById("btn-debug-llm");
      if (btnDebugLlm) btnDebugLlm.addEventListener("click", loadDebugLlm);

      var btnSearch = document.getElementById("btn-memories-search");
      if (btnSearch) btnSearch.addEventListener("click", searchMemories);
      var queryInput = document.getElementById("memories-query");
      if (queryInput) {
        queryInput.addEventListener("keydown", function (e) {
          if (e.key === "Enter") searchMemories();
        });
      }
    });
  })();
  