"""CompetitorRadar 用户界面 — 自包含 HTML，无需前端框架。"""

from fastapi import APIRouter
from fastapi.responses import HTMLResponse

from app.config import settings

router = APIRouter()

UI_HTML = r"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>CompetitorRadar - 竞品分析助手</title>
<style>
  :root { --primary: #2563eb; --primary-light: #dbeafe; --green: #16a34a; --red: #dc2626; --bg: #f8fafc; --card: #fff; --text: #1e293b; --text-muted: #64748b; --border: #e2e8f0; --radius: 10px; }
  * { margin: 0; padding: 0; box-sizing: border-box; }
  body { font-family: -apple-system, 'PingFang SC', 'Microsoft YaHei', sans-serif; background: var(--bg); color: var(--text); line-height: 1.6; }
  .container { max-width: 960px; margin: 0 auto; padding: 24px; }
  header { background: var(--card); border-bottom: 1px solid var(--border); padding: 16px 24px; }
  header h1 { font-size: 22px; font-weight: 700; display: flex; align-items: center; gap: 8px; }
  header h1 span { background: var(--primary); color: #fff; font-size: 13px; padding: 2px 10px; border-radius: 20px; font-weight: 500; }
  .status-bar { display: flex; gap: 16px; margin: 20px 0; flex-wrap: wrap; }
  .status-card { background: var(--card); border: 1px solid var(--border); border-radius: var(--radius); padding: 16px 20px; flex: 1; min-width: 170px; }
  .status-card .label { font-size: 13px; color: var(--text-muted); }
  .status-card .value { font-size: 22px; font-weight: 700; margin-top: 4px; }
  .status-dot { display: inline-block; width: 8px; height: 8px; border-radius: 50%; margin-right: 6px; }
  .status-dot.green { background: var(--green); }
  .status-dot.red { background: var(--red); }
  .card { background: var(--card); border: 1px solid var(--border); border-radius: var(--radius); padding: 24px; margin-bottom: 20px; }
  .card h2 { font-size: 18px; margin-bottom: 16px; }
  .form-row { display: flex; gap: 12px; margin-bottom: 12px; flex-wrap: wrap; }
  .form-group { flex: 1; min-width: 200px; }
  .form-group label { display: block; font-size: 14px; font-weight: 600; margin-bottom: 4px; }
  .form-group input, .form-group select { width: 100%; padding: 10px 12px; border: 1px solid var(--border); border-radius: 6px; font-size: 14px; font-family: inherit; }
  .form-group input:focus, .form-group select:focus { outline: none; border-color: var(--primary); box-shadow: 0 0 0 3px var(--primary-light); }
  .hint { font-size: 12px; color: var(--text-muted); margin-top: 2px; }
  .btn { display: inline-flex; align-items: center; gap: 6px; padding: 10px 24px; border: none; border-radius: 6px; font-size: 15px; font-weight: 600; cursor: pointer; }
  .btn-primary { background: var(--primary); color: #fff; }
  .btn-primary:hover { background: #1d4ed8; }
  .btn-primary:disabled { opacity: 0.5; cursor: not-allowed; }
  .btn-sm { padding: 4px 12px; font-size: 13px; }
  .progress-bar { margin-top: 16px; display: none; }
  .progress-bar.active { display: block; }
  .progress-track { height: 8px; background: var(--border); border-radius: 4px; overflow: hidden; }
  .progress-fill { height: 100%; background: var(--primary); width: 0; border-radius: 4px; transition: width 0.5s; }
  .progress-text { font-size: 13px; color: var(--text-muted); margin-top: 6px; }
  .report-list { list-style: none; }
  .report-item { display: flex; justify-content: space-between; align-items: center; padding: 12px 16px; border-bottom: 1px solid var(--border); cursor: pointer; }
  .report-item:hover { background: var(--bg); }
  .report-item .title { font-weight: 600; }
  .report-item .time { font-size: 13px; color: var(--text-muted); }
  .report-detail { display: none; }
  .report-detail.active { display: block; }
  body.viewing-report .card:not(.report-detail) { display: none !important; }
  .report-md { background: #fff; padding: 40px 48px; border: 1px solid var(--border); border-radius: var(--radius); max-height: 70vh; overflow-y: auto; margin-top: 12px; font-size: 15px; line-height: 1.8; color: #334155; }
  .report-md h1 { font-size: 26px; border-bottom: 3px solid var(--primary); padding-bottom: 16px; margin: 0 0 24px; color: var(--text); }
  .report-md h2 { font-size: 19px; margin: 36px 0 14px; padding-bottom: 8px; border-bottom: 1px solid var(--border); color: var(--text); scroll-margin-top: 20px; }
  .report-md h3 { font-size: 16px; margin: 24px 0 10px; color: #334155; scroll-margin-top: 20px; }
  .report-md h4 { font-size: 14px; margin: 20px 0 8px; color: #475569; }
  .report-md p { margin: 0 0 14px; }
  .report-md .table-wrap { overflow-x: auto; margin: 16px 0; }
  .report-md table { border-collapse: collapse; width: 100%; margin: 0; font-size: 13px; }
  .report-md th, .report-md td { border: 1px solid var(--border); padding: 10px 14px; text-align: left; }
  .report-md th { background: #f1f5f9; font-weight: 600; font-size: 13px; color: #475569; }
  .report-md tr:nth-child(even) td { background: #fafbfc; }
  .report-md blockquote { border-left: 4px solid var(--primary); background: var(--primary-light); padding: 14px 18px; color: #1e40af; margin: 16px 0; border-radius: 0 6px 6px 0; }
  .report-md code { background: #f1f5f9; padding: 2px 8px; border-radius: 4px; font-size: 13px; color: #dc2626; }
  .report-md pre { background: #1e293b; color: #e2e8f0; padding: 20px; border-radius: 8px; overflow-x: auto; margin: 16px 0; }
  .report-md pre code { background: none; color: inherit; padding: 0; }
  .report-md ul, .report-md ol { padding-left: 24px; margin: 10px 0; }
  .report-md li { margin: 4px 0; }
  .report-md hr { border: none; border-top: 1px solid var(--border); margin: 32px 0; }
  .report-md img { max-width: 100%; border-radius: 8px; border: 1px solid var(--border); }
  .report-md a { color: var(--primary); text-decoration: none; }
  .report-md a:hover { text-decoration: underline; }
  .report-md strong { color: #1e293b; }
  /* TOC — 可折叠，固定在报告顶部，收起时只占一条窄栏不挡内容 */
  .toc { position: sticky; top: 0; z-index: 10; background: #fff; border: 1px solid var(--border); border-radius: var(--radius); padding: 12px 20px; margin-bottom: 24px; box-shadow: 0 2px 8px rgba(0,0,0,0.06); }
  .toc-title { font-size: 15px; font-weight: 700; color: var(--text); cursor: pointer; user-select: none; display: flex; align-items: center; justify-content: space-between; }
  .toc-title .arrow { transition: transform 0.2s; font-size: 12px; color: var(--text-muted); }
  .toc.open .toc-title .arrow { transform: rotate(180deg); }
  .toc ul { list-style: none; padding: 0; margin: 0; display: none; max-height: 50vh; overflow-y: auto; }
  .toc.open ul { display: block; margin-top: 10px; border-top: 1px solid var(--border); padding-top: 8px; }
  .toc li { padding: 4px 0; }
  .toc li a { color: #475569; text-decoration: none; font-size: 14px; display: block; padding: 4px 8px; border-radius: 4px; transition: all 0.15s; }
  .toc li a:hover { background: var(--primary-light); color: var(--primary); }
  .toc .toc-sub { padding-left: 20px; }
  .toc .toc-sub a { font-size: 13px; }
  html { scroll-behavior: smooth; }
  .error-msg { background: #fef2f2; border: 1px solid #fecaca; color: var(--red); padding: 12px 16px; border-radius: 6px; margin-top: 8px; display: none; }
  .toast { position: fixed; bottom: 24px; right: 24px; background: var(--text); color: #fff; padding: 12px 20px; border-radius: 8px; font-size: 14px; display: none; z-index: 999; }
  .toast.show { display: block; }
  .toast.success { background: var(--green); }
  .toast.error { background: var(--red); }
  @media (max-width: 600px) {
    .container { padding: 12px; }
    .status-card { min-width: 100%; }
    .form-row { flex-direction: column; }
  }
</style>
</head>
<body>
<header>
  <div class="container">
    <h1>&#128269; CompetitorRadar <span>Beta</span></h1>
  </div>
</header>

<div class="container">

  <div class="status-bar">
    <div class="status-card"><div class="label">API 服务</div><div class="value" id="svc-api">检测中...</div></div>
    <div class="status-card"><div class="label">数据库</div><div class="value" id="svc-db">—</div></div>
    <div class="status-card"><div class="label">知识库</div><div class="value" id="svc-qdrant">—</div></div>
    <div class="status-card"><div class="label">调度器</div><div class="value" id="svc-scheduler">—</div></div>
    <div class="status-card"><div class="label">已完成分析</div><div class="value" id="svc-total">—</div></div>
  </div>

  <div class="card" id="alerts-card" style="display:none">
    <h2>&#128276; 监控动态</h2>
    <ul class="report-list" id="alert-list"></ul>
  </div>

  <div class="card" id="running-card" style="display:none">
    <h2>&#9203; 进行中的任务</h2>
    <div id="running-list"></div>
  </div>

  <div class="card" id="failed-card" style="display:none">
    <h2 style="display:flex;align-items:center;justify-content:space-between">&#9888; 最近失败的任务
      <button type="button" class="btn btn-sm" id="btn-clear-failed" style="background:#fef2f2;color:var(--red)">清空记录</button>
    </h2>
    <ul class="report-list" id="failed-list"></ul>
  </div>

  <div class="card" id="monitor-card">
    <h2>&#128276; 监控管理</h2>
    <div class="form-row">
      <div class="form-group">
        <label>竞品名称 *</label>
        <input type="text" id="mon-comp-name" placeholder="竞品名称1，竞品名称2（逗号分隔）">
      </div>
      <div class="form-group">
        <label>竞品网址（可选）</label>
        <input type="text" id="mon-comp-url" placeholder="（选填，逗号分隔）">
      </div>
    </div>
    <div class="form-row">
      <div class="form-group">
        <label>监控频率</label>
        <select id="mon-cron-preset">
          <option value="0 9 * * 1">每周一 9:00</option>
          <option value="0 9 * * *">每天 9:00</option>
          <option value="0 */6 * * *">每 6 小时</option>
          <option value="0 9 1 * *">每月 1 日 9:00</option>
          <option value="custom">自定义 Cron</option>
        </select>
        <input type="text" id="mon-cron-custom" placeholder="如 0 18 * * 5（每周五 18:00）" style="display:none;margin-top:6px">
      </div>
      <div class="form-group">
        <label>通知渠道</label>
        <label style="display:inline-flex;align-items:center;gap:4px;margin-right:14px;font-weight:400;cursor:pointer">
          <input type="checkbox" id="mon-channel-feishu" value="feishu"> 飞书
        </label>
        <label style="display:inline-flex;align-items:center;gap:4px;font-weight:400;cursor:pointer">
          <input type="checkbox" id="mon-channel-dingtalk" value="dingtalk"> 钉钉
        </label>
      </div>
      <div class="form-group" style="min-width:180px">
        <label>重要度（R2.2）</label>
        <label style="display:inline-flex;align-items:center;gap:4px;font-weight:400;cursor:pointer">
          <input type="checkbox" id="mon-priority"> 重要竞品（建议更高频率）
        </label>
        <div class="hint" id="mon-priority-hint"></div>
      </div>
    </div>
    <button class="btn btn-primary" id="btn-add-monitor">&#10133; 创建监控</button>
    <div class="error-msg" id="mon-error"></div>
    <div id="monitor-list-wrap" style="margin-top:20px;display:none">
      <h3 style="font-size:15px;margin-bottom:8px">已配置的监控</h3>
      <ul class="report-list" id="monitor-list"></ul>
    </div>
    <div id="trajectory-wrap" style="margin-top:20px;display:none">
      <h3 style="font-size:15px;margin-bottom:8px">📈 竞品变化轨迹</h3>
      <div class="form-row">
        <div class="form-group">
          <label>选择竞品</label>
          <select id="trajectory-comp">
            <option value="">— 选择已监控的竞品 —</option>
          </select>
        </div>
      </div>
      <ul class="report-list" id="trajectory-list"></ul>
    </div>
  </div>

  <div class="card" id="form-card">
    <h2>&#128200; 新建竞品分析</h2>
    <div class="form-group" style="min-width:100%">
      <label>竞品（最多 5 个）</label>
      <div id="comp-rows"></div>
      <button type="button" class="btn btn-sm" id="btn-add-comp" style="margin-top:8px;background:var(--primary-light);color:var(--primary)">&#10133; 添加竞品</button>
      <div class="hint" id="comp-preview"></div>
    </div>
    <div class="form-row">
      <div class="form-group">
        <label>分析重点</label>
        <input type="text" id="focus" value="全方位分析" placeholder="例如: AI功能和定价策略对比">
      </div>
      <div class="form-group">
        <label>AI 模型</label>
        <select id="model">
          <option value="deepseek-v4-flash">DeepSeek V4 Flash（推荐）</option>
          <option value="qwen3.8-max">Qwen Max</option>
        </select>
      </div>
    </div>
    <button class="btn btn-primary" id="btn-start">&#9654; 开始分析</button>
    <div class="error-msg" id="form-error"></div>
    <div class="progress-bar" id="progress-bar">
      <div style="display:flex;justify-content:space-between;font-size:13px;color:var(--text-muted);margin-bottom:4px">
        <span id="progress-stage">准备中...</span>
        <span id="progress-pct">0%</span>
      </div>
      <div class="progress-track"><div class="progress-fill" id="progress-fill"></div></div>
      <div class="progress-text" id="result-link"></div>
    </div>
  </div>

  <div class="card" id="reports-card">
    <h2 style="display:flex;align-items:center;justify-content:space-between">&#128196; 历史报告
      <button type="button" class="btn btn-sm" id="btn-refresh-reports" style="background:var(--primary-light);color:var(--primary)">&#10227; 刷新</button>
    </h2>
    <div class="form-row" style="margin:0 0 12px">
      <div class="form-group" style="min-width:180px;max-width:260px">
        <label>按竞品过滤</label>
        <select id="report-filter-comp">
          <option value="">全部竞品</option>
        </select>
      </div>
      <div style="display:flex;align-items:flex-end;justify-content:flex-end;gap:8px;flex:1">
        <button class="btn btn-sm" id="btn-prev-page" style="background:var(--primary-light);color:var(--primary)">&#8592; 上一页</button>
        <span id="page-info" style="font-size:13px;color:var(--text-muted)">—</span>
        <button class="btn btn-sm" id="btn-next-page" style="background:var(--primary-light);color:var(--primary)">下一页 &#8594;</button>
      </div>
    </div>
    <ul class="report-list" id="report-list"><li style="color:var(--text-muted)">加载中...</li></ul>
  </div>

  <div class="card" id="profile-card">
    <h2>&#128193; 竞品档案</h2>
    <div class="form-row">
      <div class="form-group">
        <label>选择竞品（查看其历史分析轨迹与关键指标演变）</label>
        <select id="profile-comp">
          <option value="">— 选择竞品 —</option>
        </select>
      </div>
    </div>
    <div class="hint" id="profile-summary"></div>
    <div id="profile-metrics"></div>
    <ul class="report-list" id="profile-list"><li style="color:var(--text-muted)">选择竞品后显示历史分析</li></ul>
  </div>

  <div class="report-detail" id="report-detail">
    <div style="display:flex;gap:8px;margin-bottom:12px;align-items:center">
      <button class="btn btn-sm btn-primary" id="btn-back">&#8592; 返回列表</button>
      <button class="btn btn-sm" id="btn-pdf" style="background:var(--green);color:#fff">&#128196; 下载 PDF</button>
    </div>
    <div class="report-md" id="report-content"></div>
  </div>
</div>

<div class="toast" id="toast"></div>

<script>
(function() {
  'use strict';

  var API = '';

  // ====== DOM refs ======
  var $ = function(id) { return document.getElementById(id); };
  var btnStart = $('btn-start');
  var btnBack = $('btn-back');
  var formError = $('form-error');
  var progressBar = $('progress-bar');
  var progressStage = $('progress-stage');
  var progressPct = $('progress-pct');
  var progressFill = $('progress-fill');
  var resultLink = $('result-link');
  var reportList = $('report-list');
  var reportDetail = $('report-detail');
  var reportContent = $('report-content');
  var formCard = $('form-card');
  var reportsCard = $('reports-card');
  var toastEl = $('toast');
  var INTERVAL = null;
  var currentReportId = null;

  // ====== API 封装 ======
  // 鉴权通过后端设置的 HttpOnly 会话 Cookie（cr_session）自动携带，浏览器无需也不可见 Key
  function apiFetch(path, options) {
    options = options || {};
    options.headers = options.headers || {};
    if (options.body && !options.headers['Content-Type']) {
      options.headers['Content-Type'] = 'application/json';
    }
    return fetch(path, options);
  }

  // ====== XSS 防护：所有外部数据进 innerHTML 前先转义 ======
  function escapeHtml(s) {
    return String(s == null ? '' : s)
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;')
      .replace(/'/g, '&#39;');
  }

  // ====== Toast ======
  function toast(msg, type) {
    toastEl.textContent = msg;
    toastEl.className = 'toast ' + (type || '') + ' show';
    setTimeout(function() { toastEl.classList.remove('show'); }, 3000);
  }

  function showError(msg) {
    formError.textContent = msg;
    formError.style.display = 'block';
  }

  function hideError() {
    formError.style.display = 'none';
  }

  // ====== Health ======
  function checkHealth() {
    apiFetch(API + '/health')
      .then(function(r) { return r.json(); })
      .then(function(d) {
        $('svc-api').innerHTML = '<span class="status-dot green"></span>正常';
        $('svc-db').innerHTML = (d.checks.database ? '<span class="status-dot green"></span>正常' : '<span class="status-dot red"></span>异常');
        $('svc-qdrant').innerHTML = (d.checks.qdrant ? '<span class="status-dot green"></span>正常' : '<span class="status-dot red"></span>异常');
        $('svc-scheduler').innerHTML = (d.checks.scheduler ? '<span class="status-dot green"></span>正常' : '<span class="status-dot red"></span>未运行');
      })
      .catch(function() {
        $('svc-api').innerHTML = '<span class="status-dot red"></span>离线';
      });
  }

  // ====== Load Reports ======
  var reportPage = 1;
  var reportFilter = '';
  function loadReports() {
    apiFetch(API + '/api/v1/reports?page=' + reportPage + '&page_size=20' + (reportFilter ? '&competitor=' + encodeURIComponent(reportFilter) : ''))
      .then(function(r) { return r.json(); })
      .then(function(d) {
        $('svc-total').textContent = d.total + ' 份';
        var totalPages = Math.max(1, Math.ceil(d.total / d.page_size));
        $('page-info').textContent = '第 ' + d.page + ' / ' + totalPages + ' 页';
        $('btn-prev-page').disabled = d.page <= 1;
        $('btn-next-page').disabled = d.page >= totalPages;
        if (!d.items || d.items.length === 0) {
          reportList.innerHTML = '<li style="color:var(--text-muted)">暂无报告，发起一次分析吧</li>';
          return;
        }
        var html = '';
        d.items.forEach(function(item) {
          var d = new Date(item.created_at);
          var time = d.toLocaleString('zh-CN', {year:'numeric',month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit'});
          html += '<li class="report-item" data-id="' + item.id + '">' +
            '<span class="title">' + escapeHtml(item.title) + '</span>' +
            '<span style="display:flex;align-items:center;gap:12px">' +
              '<span class="time">' + time + '</span>' +
              '<button class="btn btn-sm btn-del" data-id="' + item.id + '" style="background:#fef2f2;color:var(--red);padding:2px 10px">删除</button>' +
            '</span>' +
          '</li>';
        });
        reportList.innerHTML = html;
        // attach click handlers
        var items = reportList.querySelectorAll('.report-item');
        items.forEach(function(li) {
          li.addEventListener('click', function(e) {
            if (e.target.classList.contains('btn-del')) return; // 点删除按钮不触发查看
            viewReport(this.dataset.id);
          });
        });
        // attach delete handlers
        var delBtns = reportList.querySelectorAll('.btn-del');
        delBtns.forEach(function(btn) {
          btn.addEventListener('click', function(e) {
            e.stopPropagation();
            deleteReport(this.dataset.id);
          });
        });
      })
      .catch(function() {
        reportList.innerHTML = '<li style="color:var(--red)">加载失败：若提示 401，请确认「API Key」已填写（通常自动填入）</li>';
      });
  }

  // ====== 报告竞品过滤下拉 ======
  function loadReportFilterOptions() {
    apiFetch(API + '/api/v1/competitors')
      .then(function(r) { return r.json(); })
      .then(function(d) {
        var names = d.competitors || [];
        var select = $('report-filter-comp');
        var current = select.value;
        select.innerHTML = '<option value="">全部竞品</option>' +
          names.map(function(n) { return '<option value="' + escapeHtml(n) + '">' + escapeHtml(n) + '</option>'; }).join('');
        select.value = current;
      })
      .catch(function() {});
  }

  // ====== Parse competitors ======
  function parseNames(raw) {
    // 同时支持英文逗号 , 和中文逗号 ，
    return raw.split(/[,，]/).map(function(s) { return s.trim(); }).filter(function(s) { return s.length > 0; });
  }

  // ====== 动态竞品行 ======
  var MAX_COMPETITORS = 5;

  function updateCompPreview() {
    var rows = $('comp-rows').querySelectorAll('.comp-row');
    var filled = 0;
    rows.forEach(function(row) {
      if (row.querySelector('.comp-name-input').value.trim()) { filled++; }
    });
    var preview = $('comp-preview');
    if (filled === 0) {
      preview.textContent = '';
    } else {
      preview.innerHTML = '<span style="color:var(--green)">已填写 ' + filled + ' 个竞品</span>';
    }
    // 达到上限禁用添加按钮
    $('btn-add-comp').disabled = rows.length >= MAX_COMPETITORS;
  }

  function addCompetitorRow(name, url) {
    var rows = $('comp-rows');
    if (rows.querySelectorAll('.comp-row').length >= MAX_COMPETITORS) { return; }
    var row = document.createElement('div');
    row.className = 'comp-row';
    row.style.cssText = 'display:flex;gap:8px;margin-bottom:8px;align-items:center';
    row.innerHTML =
      '<input type="text" class="comp-name-input" placeholder="竞品名称" style="flex:1;padding:10px 12px;border:1px solid var(--border);border-radius:6px;font-size:14px">' +
      '<input type="text" class="comp-url-input" placeholder="竞品网址（可选）" style="flex:1.5;padding:10px 12px;border:1px solid var(--border);border-radius:6px;font-size:14px">' +
      '<button type="button" class="btn btn-sm comp-del" style="background:#fef2f2;color:var(--red);padding:6px 10px">✕</button>';
    if (name) { row.querySelector('.comp-name-input').value = name; }
    if (url) { row.querySelector('.comp-url-input').value = url; }
    row.querySelector('.comp-del').addEventListener('click', function() {
      var allRows = $('comp-rows').querySelectorAll('.comp-row');
      if (allRows.length > 1) {
        row.remove();
        updateCompPreview();
      }
    });
    row.querySelectorAll('input').forEach(function(inp) {
      inp.addEventListener('input', updateCompPreview);
    });
    rows.appendChild(row);
    updateCompPreview();
  }

  // ====== Start Analysis ======
  function startAnalysis() {
    var competitors = [];
    $('comp-rows').querySelectorAll('.comp-row').forEach(function(row) {
      var name = row.querySelector('.comp-name-input').value.trim();
      var url = row.querySelector('.comp-url-input').value.trim();
      if (name) { competitors.push({ name: name, url: url }); }
    });

    if (competitors.length === 0) { showError('请输入至少一个竞品名称'); return; }

    var body = {
      competitors: competitors,
      focus: ($('focus').value || '').trim() || '全方位分析',
      model: $('model').value
    };

    console.log('Starting analysis:', body);

    btnStart.disabled = true;
    hideError();
    progressBar.classList.add('active');
    progressStage.textContent = '正在创建任务...';
    progressFill.style.width = '2%';
    progressPct.textContent = '2%';
    resultLink.innerHTML = '';

    apiFetch(API + '/api/v1/analyze', {
      method: 'POST',
      body: JSON.stringify(body)
    })
    .then(function(r) {
      if (!r.ok) {
        return r.json().then(function(d) {
          var msg = d.detail || '';
          if (Array.isArray(msg)) {
            // FastAPI validation errors: [{loc: [...], msg: '...'}, ...]
            msg = msg.map(function(e) { return e.msg || JSON.stringify(e); }).join('; ');
          }
          throw new Error(msg || '请求失败 HTTP ' + r.status);
        });
      }
      return r.json();
    })
    .then(function(d) {
      // R4.1 缓存命中：直接显示已有报告
      if (d.status === 'cached' && d.report_id) {
        progressBar.classList.remove('active');
        btnStart.disabled = false;
        toast('已是最新分析（复用缓存）', 'success');
        viewReport(d.report_id);
        loadReports();
        return;
      }
      console.log('Task created:', d.task_id);
      toast('分析任务已启动', 'success');
      pollProgress(d.task_id);
    })
    .catch(function(e) {
      console.error('Analysis start failed:', e);
      showError('启动失败: ' + (e.message || String(e) || '未知错误'));
      progressBar.classList.remove('active');
      btnStart.disabled = false;
    });
  }

  function pollProgress(taskId) {
    var attempts = 0;
    if (INTERVAL) clearInterval(INTERVAL);

    INTERVAL = setInterval(function() {
      attempts++;
      apiFetch(API + '/api/v1/analyze/' + taskId)
        .then(function(r) { return r.json(); })
        .then(function(d) {
          var pct = Math.round(d.progress || 0);
          progressFill.style.width = pct + '%';
          progressPct.textContent = pct + '%';

          // 优先显示后端推送的 stage_message
          if (d.stage_message) { progressStage.textContent = d.stage_message; }
          else if (d.status === 'completed') { progressStage.textContent = '已完成'; }
          else if (d.status === 'failed') { progressStage.textContent = '失败'; }
          else if (d.status === 'running') { progressStage.textContent = '处理中...'; }
          else { progressStage.textContent = d.status; }

          if (d.status === 'completed') {
            clearInterval(INTERVAL);
            INTERVAL = null;
            progressFill.style.width = '100%';
            progressPct.textContent = '100%';
            if (d.report_id) {
              resultLink.innerHTML = '✅ 分析完成！<a href="#" id="lnk-report" style="color:var(--primary);font-weight:600">点击查看报告</a>';
              document.getElementById('lnk-report').addEventListener('click', function(e) { e.preventDefault(); viewReport(d.report_id); });
            } else {
              resultLink.innerHTML = '✅ 分析完成！报告正在入库...';
            }
            btnStart.disabled = false;
            toast('分析完成', 'success');
            loadReports();
          } else if (d.status === 'failed') {
            clearInterval(INTERVAL);
            INTERVAL = null;
            showError('分析失败: ' + (d.error || '未知错误'));
            btnStart.disabled = false;
          }

          if (attempts > 180) {
            clearInterval(INTERVAL);
            INTERVAL = null;
            showError('分析超时（超过15分钟），请稍后在历史报告中查看结果');
            btnStart.disabled = false;
          }
        })
        .catch(function(e) {
          console.error('Poll error:', e);
        });
    }, 5000);
  }

  // ====== Markdown to HTML ======
  function slugify(text) {
    // Strip emoji and special chars; keep Chinese/English/numbers, collapse separators
    return text.replace(/[^\w一-鿿]+/g, '-').replace(/^-+|-+$/g, '').toLowerCase();
  }

  function renderMarkdown(md) {
    // Escape HTML first
    md = md.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');

    var lines = md.split('\n');
    var out = [];
    var i = 0;

    while (i < lines.length) {
      var line = lines[i];

      // Code blocks ```
      if (/^```/.test(line)) {
        var codeLines = [];
        i++;
        while (i < lines.length && !/^```/.test(lines[i])) {
          codeLines.push(lines[i]);
          i++;
        }
        out.push('<pre><code>' + codeLines.join('\n') + '</code></pre>');
        i++; continue;
      }

      // Table: line starts and ends with |
      if (/^\|.+\|$/.test(line.trim())) {
        var tableHtml = '<table>';
        var isHeader = true;
        while (i < lines.length && /^\|.+\|$/.test(lines[i].trim())) {
          var row = lines[i].trim();
          if (/^\|[-:\s|]+\|$/.test(row)) { i++; isHeader = false; continue; } // separator
          var cells = row.slice(1, -1).split('|').map(function(c) { return c.trim(); });
          var tag = isHeader ? 'th' : 'td';
          tableHtml += '<tr>' + cells.map(function(c) { return '<' + tag + '>' + c + '</' + tag + '>'; }).join('') + '</tr>';
          isHeader = false;
          i++;
        }
        tableHtml += '</table>';
        out.push(tableHtml);
        continue;
      }

      // Headers (with anchor IDs for TOC navigation)
      if (/^#### (.+)/.test(line)) { var t = line.replace(/^#### /, ''); out.push('<h4 id="' + slugify(t) + '">' + t + '</h4>'); i++; continue; }
      if (/^### (.+)/.test(line)) { var t = line.replace(/^### /, ''); out.push('<h3 id="' + slugify(t) + '">' + t + '</h3>'); i++; continue; }
      if (/^## (.+)/.test(line)) { var t = line.replace(/^## /, ''); out.push('<h2 id="' + slugify(t) + '">' + t + '</h2>'); i++; continue; }
      if (/^# (.+)/.test(line)) { var t = line.replace(/^# /, ''); out.push('<h1 id="' + slugify(t) + '">' + t + '</h1>'); i++; continue; }

      // Horizontal rule
      if (/^(---|\*\*\*|___)\s*$/.test(line)) { out.push('<hr>'); i++; continue; }

      // Blockquote
      if (/^&gt;/.test(line)) {
        var quoteLines = [];
        while (i < lines.length && /^&gt;/.test(lines[i])) {
          quoteLines.push(lines[i].replace(/^&gt; ?/, ''));
          i++;
        }
        out.push('<blockquote>' + quoteLines.join('<br>') + '</blockquote>');
        continue;
      }

      // Unordered list
      if (/^[\-\*] /.test(line)) {
        var listHtml = '<ul>';
        while (i < lines.length && /^[\-\*] /.test(lines[i])) {
          var item = lines[i].replace(/^[\-\*] /, '');
          // Check for sub-items (indented)
          var subItems = '';
          i++;
          while (i < lines.length && /^  [\-\*] /.test(lines[i])) {
            subItems += '<li>' + lines[i].replace(/^  [\-\*] /, '') + '</li>';
            i++;
          }
          if (subItems) { item += '<ul>' + subItems + '</ul>'; }
          listHtml += '<li>' + item + '</li>';
        }
        listHtml += '</ul>';
        out.push(listHtml);
        continue;
      }

      // Ordered list
      if (/^\d+\. /.test(line)) {
        var olHtml = '<ol>';
        while (i < lines.length && /^\d+\. /.test(lines[i])) {
          olHtml += '<li>' + lines[i].replace(/^\d+\. /, '') + '</li>';
          i++;
        }
        olHtml += '</ol>';
        out.push(olHtml);
        continue;
      }

      // Empty line → paragraph break
      if (/^\s*$/.test(line)) {
        i++;
        continue;
      }

      // Regular paragraph: collect non-empty, non-special lines
      function isSpecial(l) {
        return /^\s*$/.test(l) ||              // empty
               /^#/.test(l) ||                 // headers
               /^```/.test(l) ||               // code block
               /^\|.+\|$/.test(l.trim()) ||    // table row
               /^[\-\*] /.test(l) ||           // unordered list
               /^\d+\. /.test(l) ||            // ordered list
               /^&gt;/.test(l) ||              // blockquote (escaped >)
               /^(---|\*\*\*|___)\s*$/.test(l);// hr
      }
      var paraLines = [];
      while (i < lines.length && !isSpecial(lines[i])) {
        paraLines.push(lines[i]);
        i++;
      }
      if (paraLines.length > 0) {
        out.push('<p>' + paraLines.join('<br>') + '</p>');
      }
    }

    var html = out.join('\n');

    // Inline formatting (apply after block processing)
    html = html.replace(/\*\*(.+?)\*\*/g, '<strong>$1</strong>');
    html = html.replace(/(?<!\*)\*(?!\*)(.+?)(?<!\*)\*(?!\*)/g, '<em>$1</em>');
    html = html.replace(/!\[([^\]]*)\]\(([^)]+)\)/g, '<img src="$2" alt="$1" onerror="this.style.display=\'none\'" style="max-width:100%;border-radius:6px;margin:8px 0">');
    // External links → new tab; internal anchors (#) → same page
    html = html.replace(/\[([^\]]+)\]\(#([^)]+)\)/g, '<a href="#$2">$1</a>');
    html = html.replace(/\[([^\]]+)\]\(([^)]+)\)/g, '<a href="$2" target="_blank" rel="noopener">$1</a>');
    html = html.replace(/`([^`]+)`/g, '<code>$1</code>');

    // Fix TOC anchor links: match them to actual header IDs
    // Build a map of header text (stripped) → actual id
    var headerMap = {};
    var hre = /<(h[23]) id="([^"]+)">([^<]+)<\/\1>/gi;
    var hm;
    while ((hm = hre.exec(html)) !== null) {
      headerMap[slugify(hm[3])] = hm[2];
    }

    // Rewrite all internal anchor links to match header IDs
    html = html.replace(/<a href="#([^"]*)">/gi, function(match, anchor) {
      var key = slugify(decodeURIComponent(anchor));
      var targetId = headerMap[key];
      if (targetId && targetId !== anchor) {
        return '<a href="#' + targetId + '">';
      }
      return match;
    });

    // 目录处理：检测 [TOC] 占位符，自动从标题生成目录；否则包装已有的 <ul> 列表
    if (/\[TOC\]/i.test(html)) {
      var tocUl = buildTOC(html);
      html = html.replace(/<p>\[TOC\]<\/p>/i, tocUl ? '<nav class="toc"><div class="toc-title">📋 目录 <span class="arrow">▼</span></div>' + tocUl + '</nav>' : '');
      // 删除原有的 "📋 目录" 标题，避免与 nav.toc 里的标题重复
      html = html.replace(/<h2 id="[^"]*目录[^"]*">[^<]*<\/h2>/i, '');
    } else {
      html = html.replace(
        /<h2 id="[^"]*目录[^"]*">[^<]*<\/h2>\s*(<ul>[\s\S]*?<\/ul>)/i,
        '<nav class="toc"><div class="toc-title">📋 目录 <span class="arrow">▼</span></div>$1</nav>'
      );
    }

    return html;
  }

  // 从渲染后的标题中提取 h2/h3 生成目录列表
  function buildTOC(html) {
    var re = /<(h[23]) id="([^"]+)">([^<]+)<\/\1>/gi;
    var items = [];
    var m;
    while ((m = re.exec(html)) !== null) {
      if (m[3].indexOf('目录') >= 0) continue; // 跳过"目录"标题本身
      items.push({ level: m[1], id: m[2], text: m[3] });
    }
    if (items.length === 0) return '';
    var ul = '<ul>';
    for (var j = 0; j < items.length; j++) {
      var cls = items[j].level === 'h3' ? ' class="toc-sub"' : '';
      ul += '<li' + cls + '><a href="#' + items[j].id + '">' + items[j].text + '</a></li>';
    }
    ul += '</ul>';
    return ul;
  }

  // ====== Extract logos from report data ======
  function extractLogos(report) {
    var logos = [];
    var seen = {};
    // Try from structured_data
    var sd = report.structured_data || {};
    var pricing = sd.pricing_analysis || [];
    pricing.forEach(function(p) {
      var name = p.competitor_name;
      if (name && !seen[name]) {
        seen[name] = true;
        logos.push({ name: name });
      }
    });
    // Fallback: extract from title
    if (logos.length === 0) {
      var title = report.title || '';
      var parts = title.split(/\s*(?:vs|V[Ss]|对比|和)\s*/);
      parts.forEach(function(p) {
        p = p.replace(/竞品分析报告|分析报告|报告/g, '').trim();
        if (p && !seen[p]) { seen[p] = true; logos.push({ name: p }); }
      });
    }
    return logos;
  }

  // ====== View Report ======
  function viewReport(reportId) {
    // 进入报告详情视图:其余卡片由 CSS body.viewing-report 统一隐藏,滚动到报告顶部
    document.body.classList.add('viewing-report');
    reportDetail.classList.add('active');
    reportContent.innerHTML = '<p>加载中...</p>';
    currentReportId = reportId;
    reportDetail.scrollIntoView({ behavior: 'smooth', block: 'start' });

    apiFetch(API + '/api/v1/reports/' + reportId)
      .then(function(r) { return r.json(); })
      .then(function(d) {
        var logos = extractLogos(d);
        var logoBar = '';
        if (logos.length > 0) {
          logoBar = '<div style="display:flex;gap:24px;align-items:center;padding:16px 0;border-bottom:1px solid var(--border);margin-bottom:24px;flex-wrap:wrap">';
          logos.forEach(function(l) {
            logoBar += '<div style="text-align:center"><div style="width:48px;height:48px;border-radius:50%;background:var(--primary-light);display:flex;align-items:center;justify-content:center;font-size:20px;font-weight:700;color:var(--primary);margin:0 auto 4px">' + escapeHtml(l.name.charAt(0)) + '</div><div style="font-size:12px;color:var(--text-muted)">' + escapeHtml(l.name) + '</div></div>';
          });
          logoBar += '</div>';
        }

        var html = renderMarkdown(d.content || '(空报告)');
        reportContent.innerHTML = logoBar + html;
      })
      .catch(function(e) {
        reportContent.innerHTML = '<p style="color:var(--red)">加载失败: ' + e.message + '</p>';
      });
  }

  function closeReport() {
    document.body.classList.remove('viewing-report');
    reportDetail.classList.remove('active');
  }

  function deleteReport(reportId) {
    if (!confirm('确定删除这份报告吗？删除后不可恢复。')) { return; }
    apiFetch(API + '/api/v1/reports/' + reportId, { method: 'DELETE' })
      .then(function(r) {
        if (!r.ok) { throw new Error('删除失败 HTTP ' + r.status); }
        return r.json();
      })
      .then(function() {
        toast('报告已删除', 'success');
        loadReports();
      })
      .catch(function(e) {
        toast('删除失败: ' + e.message, 'error');
      });
  }

  // ====== 下载 PDF（用 fetch + blob 携带 API Key，普通 <a download> 带不了头） ======
  function downloadPdf() {
    if (!currentReportId) { return; }
    var btn = $('btn-pdf');
    btn.textContent = '⏳ 生成中...';
    btn.disabled = true;

    apiFetch(API + '/api/v1/reports/' + currentReportId + '/pdf')
      .then(function(r) {
        if (!r.ok) {
          return r.json().then(function(d) {
            throw new Error(d.detail || ('PDF 生成失败 HTTP ' + r.status));
          });
        }
        return r.blob();
      })
      .then(function(blob) {
        var url = URL.createObjectURL(blob);
        var a = document.createElement('a');
        a.href = url;
        a.download = 'report_' + currentReportId.slice(0, 8) + '.pdf';
        document.body.appendChild(a);
        a.click();
        a.remove();
        setTimeout(function() { URL.revokeObjectURL(url); }, 2000);
        toast('PDF 已生成', 'success');
      })
      .catch(function(e) {
        toast('PDF 下载失败: ' + e.message, 'error');
      })
      .finally(function() {
        btn.textContent = '📄 下载 PDF';
        btn.disabled = false;
      });
  }

  // ====== Init ======
  btnStart.addEventListener('click', startAnalysis);
  btnBack.addEventListener('click', closeReport);
  $('btn-pdf').addEventListener('click', downloadPdf);
  $('btn-add-monitor').addEventListener('click', createMonitor);
  $('mon-cron-preset').addEventListener('change', function() {
    $('mon-cron-custom').style.display = this.value === 'custom' ? '' : 'none';
  });
  $('mon-priority').addEventListener('change', function() {
    // 重要竞品：建议更高频率；若还在默认"每周一"，自动切到"每 6 小时"
    if (this.checked && $('mon-cron-preset').value === '0 9 * * 1') {
      $('mon-cron-preset').value = '0 */6 * * *';
    }
    $('mon-priority-hint').textContent = this.checked
      ? '重要竞品：建议每 6 小时或每天监控，及时掌握变化'
      : '';
  });
  $('btn-add-comp').addEventListener('click', function() { addCompetitorRow('', ''); });
  $('trajectory-comp').addEventListener('change', function() { loadTrajectory(this.value); });
  $('profile-comp').addEventListener('change', function() { loadProfile(this.value); });
  addCompetitorRow('', '');
  addCompetitorRow('', '');
  checkHealth();
  loadReports();
  loadAlerts();
  loadRunningTasks();
  loadFailedTasks();
  loadMonitors();
  loadTrajectoryCompetitors();
  loadProfileCompetitors();
  loadReportFilterOptions();
  setInterval(checkHealth, 30000);
  setInterval(loadRunningTasks, 5000);  // 恢复/跟踪进行中任务
  setInterval(loadReports, 60000);      // 定时刷新历史报告列表
  $('btn-refresh-reports').addEventListener('click', function() {
    loadReports();
    toast('报告列表已刷新', 'success');
  });
  // 分页与竞品过滤
  $('btn-prev-page').addEventListener('click', function() {
    if (reportPage > 1) { reportPage--; loadReports(); }
  });
  $('btn-next-page').addEventListener('click', function() {
    reportPage++; loadReports();
  });
  $('report-filter-comp').addEventListener('change', function() {
    reportFilter = this.value;
    reportPage = 1;
    loadReports();
  });
  $('btn-clear-failed').addEventListener('click', clearFailedTasks);

  // 目录折叠：点击标题切换展开/收起（事件委托）
  reportContent.addEventListener('click', function(e) {
    var title = e.target.closest('.toc-title');
    if (title) {
      var toc = title.closest('.toc');
      if (toc) { toc.classList.toggle('open'); }
    }
  });

  // ====== Load monitor alerts ======
  function loadAlerts() {
    apiFetch(API + '/api/v1/monitor/alerts?limit=20')
      .then(function(r) { return r.json(); })
      .then(function(d) {
        if (!d.alerts || d.alerts.length === 0) { return; }
        var card = $('alerts-card');
        card.style.display = '';
        var html = '';
        var typeEmoji = {
          price_change: '💰', new_feature: '🆕',
          sentiment_shift: '💬', funding_event: '💸', unknown: 'ℹ️'
        };
        var sevColor = { high: 'var(--red)', medium: '#d97706', low: 'var(--green)' };
        d.alerts.forEach(function(a) {
          var emoji = typeEmoji[a.change_type] || 'ℹ️';
          var color = sevColor[a.severity] || 'var(--text-muted)';
          var time = new Date(a.created_at).toLocaleString('zh-CN', {month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit'});
          html += '<li class="report-item" style="cursor:default">' +
            '<span class="title" style="color:' + color + '">' + emoji + ' ' + escapeHtml(a.competitor_name) + ' — ' + escapeHtml(a.detail) + '</span>' +
            '<span class="time">' + time + '</span>' +
            '</li>';
        });
        $('alert-list').innerHTML = html;
      })
      .catch(function() {});
  }

  // ====== 进行中的任务（刷新页面后恢复进度） ======
  var hadRunning = false;
  function loadRunningTasks() {
    apiFetch(API + '/api/v1/analyze/tasks?status=running&limit=5')
      .then(function(r) { return r.json(); })
      .then(function(d) {
        var items = (d.items || []).filter(function(t) { return t.status === 'running'; });
        var card = $('running-card');
        var list = $('running-list');
        if (items.length === 0) {
          if (hadRunning) { loadReports(); }  // 任务跑完，刷新报告列表
          hadRunning = false;
          card.style.display = 'none';
          return;
        }
        hadRunning = true;
        card.style.display = '';
        var html = items.map(function(t) {
          var pct = Math.round(t.progress || 0);
          var names = (t.competitors || []).join('、') || '未知竞品';
          return '<div style="margin-bottom:14px">' +
            '<div style="display:flex;justify-content:space-between;font-size:13px;color:var(--text-muted)">' +
              '<span>' + escapeHtml(names) + '</span>' +
              '<span>' + escapeHtml(t.stage_message || (pct + '%')) + '</span>' +
            '</div>' +
            '<div class="progress-track"><div class="progress-fill" style="width:' + pct + '%"></div></div>' +
          '</div>';
        }).join('');
        list.innerHTML = html;
      })
      .catch(function() {});
  }

  // ====== 最近失败的任务（含错误原因） ======
  function loadFailedTasks() {
    apiFetch(API + '/api/v1/analyze/tasks?status=failed&limit=5')
      .then(function(r) { return r.json(); })
      .then(function(d) {
        var items = d.items || [];
        var card = $('failed-card');
        if (items.length === 0) { card.style.display = 'none'; return; }
        card.style.display = '';
        var html = items.map(function(t) {
          var names = (t.competitors || []).join('、') || '未知竞品';
          var err = t.error_message || '未知错误';
          return '<li class="report-item" style="cursor:default" title="' + escapeHtml(err) + '">' +
            '<span class="title" style="color:var(--red)">' + escapeHtml(names) + '</span>' +
            '<span class="time">' + escapeHtml(err.length > 60 ? err.slice(0, 60) + '…' : err) + '</span>' +
          '</li>';
        }).join('');
        $('failed-list').innerHTML = html;
      })
      .catch(function() {});
  }

  // ====== 清空失败任务 ======
  function clearFailedTasks() {
    if (!confirm('确定清空所有失败任务记录吗？此操作不可恢复。')) { return; }
    apiFetch(API + '/api/v1/analyze/tasks/failed', { method: 'DELETE' })
      .then(function(r) {
        if (!r.ok) { throw new Error('清空失败 HTTP ' + r.status); }
        return r.json();
      })
      .then(function(d) {
        toast('已清空 ' + (d.deleted || 0) + ' 条失败记录', 'success');
        loadFailedTasks();
      })
      .catch(function(e) { toast('清空失败: ' + e.message, 'error'); });
  }

  // ====== 监控管理 ======
  function cronLabel(cron) {
    var map = {
      '0 9 * * 1': '每周一 9:00',
      '0 9 * * *': '每天 9:00',
      '0 */6 * * *': '每 6 小时',
      '0 9 1 * *': '每月 1 日 9:00'
    };
    return map[cron] || cron;
  }

  function fmtTime(s) {
    if (!s) return '—';
    return String(s).slice(0, 16).replace('T', ' ');
  }

  function loadMonitors() {
    apiFetch(API + '/api/v1/monitor')
      .then(function(r) { return r.json(); })
      .then(function(d) {
        var items = d.monitors || [];
        var wrap = $('monitor-list-wrap');
        var list = $('monitor-list');
        if (items.length === 0) { wrap.style.display = 'none'; return; }
        wrap.style.display = '';
        var html = items.map(function(m) {
          var names = (m.competitors || []).join('、');
          var channels = (m.notify_channels || []).map(function(c) {
            return c === 'feishu' ? '飞书' : (c === 'dingtalk' ? '钉钉' : c);
          }).join('、');
          var priorityBadge = m.priority === 'high'
            ? '<span style="background:#fef2f2;color:var(--red);padding:1px 8px;border-radius:10px;font-size:12px">重要</span>' : '';
          return '<li class="report-item" style="cursor:default">' +
            '<span class="title">' + escapeHtml(names) + ' ' + priorityBadge + '</span>' +
            '<span style="display:flex;align-items:center;gap:10px;font-size:13px;color:var(--text-muted);flex-wrap:wrap">' +
              '<span>⏰ ' + escapeHtml(cronLabel(m.schedule)) + '</span>' +
              '<span>下次 ' + escapeHtml(fmtTime(m.next_run)) + '</span>' +
              '<span>最近 ' + escapeHtml(fmtTime(m.last_run_at)) + '</span>' +
              (channels ? '<span>📣 ' + escapeHtml(channels) + '</span>' : '') +
              '<button class="btn btn-sm btn-del" data-id="' + m.id + '" style="background:#fef2f2;color:var(--red);padding:2px 10px">删除</button>' +
            '</span>' +
          '</li>';
        }).join('');
        list.innerHTML = html;
        list.querySelectorAll('.btn-del').forEach(function(btn) {
          btn.addEventListener('click', function(e) {
            e.stopPropagation();
            deleteMonitor(this.dataset.id);
          });
        });
      })
      .catch(function() {});
  }

  function createMonitor() {
    var names = parseNames(($('mon-comp-name').value || '').trim());
    var err = $('mon-error');
    err.style.display = 'none';
    if (names.length === 0) { err.textContent = '请输入至少一个竞品名称'; err.style.display = 'block'; return; }
    if (names.length > 5) { err.textContent = '最多 5 个竞品'; err.style.display = 'block'; return; }

    var urls = parseNames(($('mon-comp-url').value || '').trim());
    var competitors = names.map(function(name, i) { return { name: name, url: urls[i] || '' }; });

    var cron = $('mon-cron-preset').value;
    if (cron === 'custom') {
      cron = ($('mon-cron-custom').value || '').trim();
      if (!cron) { err.textContent = '请填写自定义 Cron 表达式'; err.style.display = 'block'; return; }
      // 校验 Cron 格式：必须是 5 个空格分隔的字段（分 时 日 月 周）
      var parts = cron.split(/\s+/).filter(function(s) { return s.length > 0; });
      if (parts.length !== 5) {
        err.textContent = 'Cron 表达式格式错误：应为 5 个字段（分 时 日 月 周），如 "0 9 * * 1"';
        err.style.display = 'block';
        return;
      }
    }

    var channels = [];
    if ($('mon-channel-feishu').checked) channels.push('feishu');
    if ($('mon-channel-dingtalk').checked) channels.push('dingtalk');

    var btn = $('btn-add-monitor');
    btn.disabled = true;
    apiFetch(API + '/api/v1/monitor', {
      method: 'POST',
      body: JSON.stringify({
        competitors: competitors,
        schedule_cron: cron,
        notify_channels: channels,
        priority: $('mon-priority').checked ? 'high' : 'normal'
      })
    })
    .then(function(r) {
      if (!r.ok) { return r.json().then(function(d) { throw new Error(d.detail || ('创建失败 HTTP ' + r.status)); }); }
      return r.json();
    })
    .then(function() {
      toast('监控已创建', 'success');
      $('mon-comp-name').value = '';
      $('mon-comp-url').value = '';
      loadMonitors();
    })
    .catch(function(e) {
      err.textContent = '创建失败: ' + (e.message || '未知错误');
      err.style.display = 'block';
    })
    .finally(function() { btn.disabled = false; });
  }

  function deleteMonitor(jobId) {
    if (!confirm('确定删除这个监控任务吗？')) { return; }
    apiFetch(API + '/api/v1/monitor/' + jobId, { method: 'DELETE' })
      .then(function(r) {
        if (!r.ok) { throw new Error('删除失败 HTTP ' + r.status); }
        return r.json();
      })
      .then(function() { toast('监控已删除', 'success'); loadMonitors(); })
      .catch(function(e) { toast('删除失败: ' + e.message, 'error'); });
  }

  // ====== 竞品变化轨迹（R2.3） ======
  function loadTrajectoryCompetitors() {
    apiFetch(API + '/api/v1/monitor')
      .then(function(r) { return r.json(); })
      .then(function(d) {
        var names = [];
        (d.monitors || []).forEach(function(m) {
          (m.competitors || []).forEach(function(c) {
            if (names.indexOf(c) < 0) { names.push(c); }
          });
        });
        var select = $('trajectory-comp');
        var current = select.value;
        select.innerHTML = '<option value="">— 选择已监控的竞品 —</option>' +
          names.map(function(n) { return '<option value="' + escapeHtml(n) + '">' + escapeHtml(n) + '</option>'; }).join('');
        select.value = current;
        $('trajectory-wrap').style.display = names.length > 0 ? '' : 'none';
        if (current) { loadTrajectory(current); }
      })
      .catch(function() {});
  }

  function loadTrajectory(competitor) {
    var list = $('trajectory-list');
    if (!competitor) { list.innerHTML = ''; return; }
    apiFetch(API + '/api/v1/monitor/alerts?competitor=' + encodeURIComponent(competitor) + '&limit=30')
      .then(function(r) { return r.json(); })
      .then(function(d) {
        var alerts = d.alerts || [];
        if (alerts.length === 0) {
          list.innerHTML = '<li style="color:var(--text-muted)">暂无该竞品的变化记录</li>';
          return;
        }
        var typeEmoji = { price_change: '💰', new_feature: '🆕', sentiment_shift: '💬', funding_event: '💸', unknown: 'ℹ️' };
        var sevColor = { high: 'var(--red)', medium: '#d97706', low: 'var(--green)' };
        var html = alerts.map(function(a) {
          var emoji = typeEmoji[a.change_type] || 'ℹ️';
          var color = sevColor[a.severity] || 'var(--text-muted)';
          var time = new Date(a.created_at).toLocaleString('zh-CN', { month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit' });
          return '<li class="report-item" style="cursor:default">' +
            '<span class="title" style="color:' + color + '">' + emoji + ' ' + escapeHtml(a.detail) + '</span>' +
            '<span class="time">' + time + '</span>' +
          '</li>';
        }).join('');
        list.innerHTML = html;
      })
      .catch(function() { list.innerHTML = '<li style="color:var(--red)">加载失败</li>'; });
  }

  // ====== 竞品档案（R3.1） ======
  function loadProfileCompetitors() {
    apiFetch(API + '/api/v1/competitors')
      .then(function(r) { return r.json(); })
      .then(function(d) {
        var names = d.competitors || [];
        var select = $('profile-comp');
        var current = select.value;
        select.innerHTML = '<option value="">— 选择竞品 —</option>' +
          names.map(function(n) { return '<option value="' + escapeHtml(n) + '">' + escapeHtml(n) + '</option>'; }).join('');
        select.value = current;
        if (current) { loadProfile(current); }
      })
      .catch(function() {});
  }

  function loadProfile(name) {
    var list = $('profile-list');
    var summary = $('profile-summary');
    var metricsEl = $('profile-metrics');
    if (!name) {
      list.innerHTML = '<li style="color:var(--text-muted)">选择竞品后显示历史分析</li>';
      summary.textContent = '';
      metricsEl.innerHTML = '';
      return;
    }
    summary.textContent = '加载中...';
    list.innerHTML = '';
    metricsEl.innerHTML = '';
    apiFetch(API + '/api/v1/reports?competitor=' + encodeURIComponent(name) + '&page_size=10')
      .then(function(r) { return r.json(); })
      .then(function(d) {
        var items = d.items || [];
        summary.textContent = '该竞品共 ' + d.total + ' 份历史分析（展示最近 ' + items.length + ' 份）';
        if (items.length === 0) {
          list.innerHTML = '<li style="color:var(--text-muted)">暂无该竞品的分析记录</li>';
          return;
        }
        // 并行拉详情，提取关键指标（价格带、口碑正面率），聚合为演变表
        Promise.all(items.map(function(r) {
          return apiFetch(API + '/api/v1/reports/' + r.id).then(function(x) { return x.json(); });
        })).then(function(details) {
          metricsEl.innerHTML = buildProfileMetrics(details, items, name);
          // 渲染报告列表
          list.innerHTML = items.map(function(r) {
            return '<li class="report-item" data-id="' + r.id + '">' +
              '<span class="title">' + escapeHtml(r.title) + '</span>' +
              '<span class="time" style="cursor:default">' + escapeHtml(fmtTime(r.created_at)) + '</span>' +
            '</li>';
          }).join('');
          // 点击查看报告
          list.querySelectorAll('.report-item').forEach(function(li) {
            li.addEventListener('click', function() { viewReport(this.dataset.id); });
          });
        });
      })
      .catch(function() { list.innerHTML = '<li style="color:var(--red)">加载失败</li>'; summary.textContent = ''; metricsEl.innerHTML = ''; });
  }

  // 从每份报告的结构化数据中提取该竞品的关键指标，渲染为演变表
  function buildProfileMetrics(details, items, name) {
    var rows = '';
    for (var i = 0; i < items.length; i++) {
      var pricing = '—', sentiment = '—';
      var sd = details[i].structured_data || {};
      (sd.pricing_analysis || []).forEach(function(p) {
        if (p.competitor_name === name) {
          var prices = (p.plans || []).map(function(pl) { return pl.price; }).filter(Boolean);
          pricing = prices.length ? prices.join(' / ') : (p.summary || '—');
        }
      });
      (sd.sentiment_analysis || []).forEach(function(s) {
        if (s.competitor_name === name) {
          var pos = s.positive_pct;
          if (typeof pos === 'number') { sentiment = '正面 ' + Math.round(pos) + '%'; }
        }
      });
      rows += '<tr>' +
        '<td style="padding:8px 10px;border:1px solid var(--border)">' + escapeHtml(fmtTime(items[i].created_at)) + '</td>' +
        '<td style="padding:8px 10px;border:1px solid var(--border)">' + escapeHtml(pricing) + '</td>' +
        '<td style="padding:8px 10px;border:1px solid var(--border)">' + escapeHtml(sentiment) + '</td>' +
      '</tr>';
    }
    return '<h3 style="font-size:15px;margin:12px 0 8px">📈 关键指标演变（价格带 / 口碑）</h3>' +
      '<div style="overflow-x:auto"><table style="border-collapse:collapse;width:100%;font-size:13px">' +
      '<thead><tr style="background:#f1f5f9">' +
      '<th style="padding:8px 10px;border:1px solid var(--border);text-align:left">分析时间</th>' +
      '<th style="padding:8px 10px;border:1px solid var(--border);text-align:left">价格带</th>' +
      '<th style="padding:8px 10px;border:1px solid var(--border);text-align:left">口碑正面率</th>' +
      '</tr></thead><tbody>' + rows + '</tbody></table></div>';
  }

  console.log('CompetitorRadar UI ready');
})();
</script>
</body>
</html>"""


@router.get("/", response_class=HTMLResponse)
async def home():
    """CompetitorRadar 主页。

    设置 HttpOnly 会话 Cookie（值为 API_AUTH_KEY），供页面同源请求自动携带鉴权。
    Key 不暴露在 HTML/JS 中，浏览器无需也不可见。
    """
    response = HTMLResponse(content=UI_HTML)
    if settings.api_auth_key:
        response.set_cookie(
            key="cr_session",
            value=settings.api_auth_key,
            httponly=True,
            samesite="lax",
            path="/",
        )
    return response
