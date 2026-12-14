/*
 * @filename: app.js
 * 控制台前端：登录、账户列表、创建 token、IP 白名单提示。原生 JS，零依赖。
 */

(function () {
  'use strict';

  var $ = function (id) { return document.getElementById(id); };
  var BASE = location.pathname.replace(/\/+$/, '');
  var TOKEN_CACHE_KEY = 'wp1_tokens';

  var state = {
    user: '',
    entry: BASE,
    accounts: [],
    mcpId: ''
  };

  // ---------- 基础 ----------

  function api(path, options) {
    options = options || {};
    var init = { method: options.method || 'GET', headers: {} };
    if (options.body !== undefined) {
      init.headers['Content-Type'] = 'application/json';
      init.body = JSON.stringify(options.body);
    }
    return fetch(BASE + path, init).then(function (r) {
      return r.json().then(function (data) {
        if (r.status === 401) {
          // 会话失效：重新加载，由服务端返回拦截页
          window.location.reload();
          throw new Error(data.error || '未登录');
        }
        if (!data.ok) throw new Error(data.error || '请求失败');
        return data;
      });
    });
  }

  function copyText(text) {
    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(text).catch(function () { fallbackCopy(text); });
    } else {
      fallbackCopy(text);
    }
  }

  function fallbackCopy(text) {
    var ta = document.createElement('textarea');
    ta.value = text;
    ta.style.position = 'fixed';
    ta.style.opacity = '0';
    document.body.appendChild(ta);
    ta.select();
    try { document.execCommand('copy'); } catch (e) {}
    document.body.removeChild(ta);
  }

  function escapeHtml(s) {
    return String(s).replace(/[&<>"']/g, function (c) {
      return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c];
    });
  }

  function showNotice(text) {
    var el = $('notice');
    if (!text) { el.hidden = true; return; }
    el.textContent = text;
    el.hidden = false;
  }

  function fmtTime(ts) {
    if (!ts) return '--';
    return new Date(ts * 1000).toLocaleString('zh-CN');
  }

  function loadTokenCache() {
    try { return JSON.parse(localStorage.getItem(TOKEN_CACHE_KEY)) || {}; }
    catch (e) { return {}; }
  }

  function cacheToken(accountId, token) {
    var cache = loadTokenCache();
    cache[accountId] = token;
    try { localStorage.setItem(TOKEN_CACHE_KEY, JSON.stringify(cache)); } catch (e) {}
  }

  function removeTokenCache(accountId) {
    var cache = loadTokenCache();
    delete cache[accountId];
    try { localStorage.setItem(TOKEN_CACHE_KEY, JSON.stringify(cache)); } catch (e) {}
  }

  // ---------- 工具栏 ----------

  function bindToolbar() {
    $('btnLogout').addEventListener('click', function () {
      api('/api/logout', { method: 'POST' })
        .catch(function () {})
        .finally(function () {
          window.location.href = '/';
        });
    });
  }

  // ---------- 账户 ----------

  function renderAccounts() {
    var list = state.accounts;
    if (!list.length) {
      $('accountList').innerHTML =
        '<div class="empty">还没有账户。点右上角「新建账户」，填公众号 AppID / AppSecret 生成 MCP token。</div>';
      renderMcpAccounts();
      return;
    }
    var cache = loadTokenCache();
    var html = '';
    for (var i = 0; i < list.length; i++) {
      var a = list[i];
      var enabled = a.enabled;
      var cached = !!cache[a.id];
      var name = a.nickname || a.name || a.appid;
      var avatar = a.head_image
        ? '<img class="acc-avatar" src="' + escapeHtml(a.head_image) + '" alt="">'
        : '<span class="acc-avatar acc-avatar-text">' + escapeHtml(name.slice(0, 1)) + '</span>';
      var badges = '';
      if (a.account_type_text) badges += '<span class="pill pill-muted">' + escapeHtml(a.account_type_text) + '</span>';
      if (a.principal_type_text) badges += '<span class="pill pill-muted">' + escapeHtml(a.principal_type_text) + '</span>';
      badges += '<span class="pill ' + (a.is_verified ? 'pill-ok' : 'pill-muted') + '">' +
        (a.is_verified ? '已认证' : '未认证') + '</span>';

      html += '<div class="acc-row' + (enabled ? '' : ' is-disabled') + '">' +
        '<div class="acc-head">' + avatar +
          '<div class="acc-main">' +
            '<div class="acc-title">' +
              '<span class="acc-name">' + escapeHtml(name) + '</span>' +
              '<span class="pill ' + (enabled ? 'pill-ok' : 'pill-err') + '">' + (enabled ? '启用' : '已禁用') + '</span>' +
              badges +
              (cached ? '<span class="pill pill-muted">token 已缓存本地</span>' : '') +
            '</div>' +
            '<div class="acc-meta">AppID ' + escapeHtml(a.appid) +
              ' · Secret 尾号 ' + escapeHtml(a.appsecret_tail || '--') +
              ' · 最近调用 ' + fmtTime(a.last_used_at) +
            '</div>' +
            '<div class="acc-token">' +
              '<code title="' + escapeHtml(a.token) + '">' + escapeHtml(a.token) + '</code>' +
              '<button class="btn btn-mini" data-copy-token="' + escapeHtml(a.id) + '">复制 token</button>' +
            '</div>' +
          '</div>' +
        '</div>' +
        '<div class="acc-actions">' +
          '<button class="btn btn-mini" data-toggle="' + escapeHtml(a.id) + '">' +
            (enabled ? '禁用' : '启用') +
          '</button>' +
          '<button class="btn btn-mini btn-danger" data-del="' + escapeHtml(a.id) + '">删除</button>' +
        '</div>' +
      '</div>';
    }
    $('accountList').innerHTML = html;
    renderMcpAccounts();

    each('[data-copy-token]', function (btn) {
      btn.addEventListener('click', function () {
        var id = this.getAttribute('data-copy-token');
        var acc = findAccount(id);
        if (!acc) return;
        copyText(acc.token);
        showNotice('token 已复制：' + acc.name);
      });
    });

    each('[data-toggle]', function (btn) {
      btn.addEventListener('click', function () {
        var id = this.getAttribute('data-toggle');
        var acc = findAccount(id);
        if (!acc) return;
        btn.disabled = true;
        api('/api/accounts/' + encodeURIComponent(id) + '/enabled', {
          method: 'POST',
          body: { enabled: !acc.enabled }
        })
          .then(function () { return loadAccounts(); })
          .catch(function (e) { showNotice('操作失败：' + e.message); })
          .finally(function () { btn.disabled = false; });
      });
    });

    each('[data-del]', function (btn) {
      btn.addEventListener('click', function () {
        var id = this.getAttribute('data-del');
        var acc = findAccount(id);
        if (!acc) return;
        var label = acc.nickname || acc.name || acc.appid;
        askConfirm(
          '删除账户「' + label + '」？删除后该账户的 MCP token 立即失效，不可恢复。',
          function () {
            btn.disabled = true;
            api('/api/accounts/' + encodeURIComponent(id), { method: 'DELETE' })
              .then(function () {
                removeTokenCache(id);
                showNotice('已删除账户：' + label);
                return loadAccounts();
              })
              .catch(function (e) { showNotice('删除失败：' + e.message); })
              .finally(function () { btn.disabled = false; });
          }
        );
      });
    });
  }

  // 自定义二次确认（规范禁止原生 confirm）
  var confirmCallback = null;

  function askConfirm(text, onOk) {
    $('confirmText').textContent = text;
    confirmCallback = onOk;
    $('confirmModal').hidden = false;
    $('confirmOk').focus();
  }

  function closeConfirm() {
    $('confirmModal').hidden = true;
    confirmCallback = null;
  }

  function bindConfirm() {
    $('confirmCancel').addEventListener('click', closeConfirm);
    $('confirmOk').addEventListener('click', function () {
      var fn = confirmCallback;
      closeConfirm();
      if (fn) fn();
    });
    $('confirmModal').addEventListener('click', function (e) {
      if (e.target === this) closeConfirm();
    });
    document.addEventListener('keydown', function (e) {
      if (e.key === 'Escape' && !$('confirmModal').hidden) closeConfirm();
    });
  }

  function each(selector, fn) {
    var nodes = document.querySelectorAll(selector);
    for (var i = 0; i < nodes.length; i++) fn(nodes[i]);
  }

  function findAccount(id) {
    for (var i = 0; i < state.accounts.length; i++) {
      if (state.accounts[i].id === id) return state.accounts[i];
    }
    return null;
  }

  function loadAccounts() {
    return api('/api/accounts').then(function (data) {
      state.accounts = data.data.items || [];
      renderAccounts();
    });
  }

  // ---------- 新建账户 ----------

  function openCreate() {
    $('createError').hidden = true;
    $('createdBox').hidden = true;
    $('createModal').hidden = false;
    $('accAppid').focus();
  }

  function closeCreate() {
    $('createModal').hidden = true;
  }

  function submitCreate() {
    var appid = $('accAppid').value.trim();
    var secret = $('accSecret').value.trim();
    if (!appid) { showCreateError('AppID 不能为空'); return; }
    if (!secret) { showCreateError('AppSecret 不能为空'); return; }

    var btn = $('createSubmit');
    btn.disabled = true;
    btn.textContent = '校验中…';
    api('/api/accounts', {
      method: 'POST',
      body: { appid: appid, appsecret: secret }
    })
      .then(function (data) {
        var acc = data.data;
        cacheToken(acc.id, acc.token);
        $('createdToken').textContent = acc.token;
        $('createdHint').textContent = '已识别公众号「' + (acc.nickname || acc.name) + '」' +
          (acc.account_type_text ? ' · ' + acc.account_type_text : '') +
          '。token 已缓存到本地浏览器，复制给智能体即可。';
        $('createdBox').hidden = false;
        $('accAppid').value = '';
        $('accSecret').value = '';
        $('createError').hidden = true;
        return loadAccounts();
      })
      .catch(function (e) { showCreateError(e.message); })
      .finally(function () {
        btn.disabled = false;
        btn.textContent = '创建';
      });
  }

  function showCreateError(text) {
    $('createError').textContent = text;
    $('createError').hidden = false;
  }

  function bindCreate() {
    $('btnCreate').addEventListener('click', openCreate);
    $('createClose').addEventListener('click', closeCreate);
    $('createCancel').addEventListener('click', closeCreate);
    $('createSubmit').addEventListener('click', submitCreate);
    $('createModal').addEventListener('click', function (e) {
      if (e.target === $('createModal')) closeCreate();
    });
    $('btnCopyToken').addEventListener('click', function () {
      copyText($('createdToken').textContent);
      showNotice('token 已复制');
    });
    document.addEventListener('keydown', function (e) {
      if (e.key === 'Escape' && !$('createModal').hidden) closeCreate();
    });
  }

  // ---------- IP / MCP ----------

  function loadServerInfo() {
    return api('/api/server-info').then(function (data) {
      var d = data.data;
      $('entryPill').textContent = '/' + d.entry;
      state.entry = d.entry;
      $('egressIp').textContent = d.egress_ip || '获取失败，请手动查服务器出口 IP';
      $('egressIp').setAttribute('data-ip', d.egress_ip || '');
      state.bridge = d.bridge || {};
      $('mcpPath').textContent = location.origin + '/mcp';
      renderMcpSample();
    }).catch(function (e) {
      showNotice('读取服务器信息失败：' + e.message);
    });
  }

  // 当前选中的账户：MCP 示例与复制内容都用它
  function selectedAccount() {
    var acc = findAccount(state.mcpId);
    return acc || state.accounts[0] || null;
  }

  function closeSelect() {
    $('mcpMenu').hidden = true;
    $('mcpTrigger').setAttribute('aria-expanded', 'false');
    $('mcpTrigger').classList.remove('is-open');
  }

  function openSelect() {
    $('mcpMenu').hidden = false;
    $('mcpTrigger').setAttribute('aria-expanded', 'true');
    $('mcpTrigger').classList.add('is-open');
  }

  function pickAccount(id) {
    state.mcpId = id;
    closeSelect();
    renderMcpAccounts();
  }

  function bindSelect() {
    $('mcpTrigger').addEventListener('click', function () {
      if ($('mcpMenu').hidden) {
        openSelect();
      } else {
        closeSelect();
      }
    });

    $('mcpMenu').addEventListener('click', function (e) {
      var item = e.target.closest('[data-value]');
      if (item) pickAccount(item.getAttribute('data-value'));
    });

    document.addEventListener('click', function (e) {
      if ($('mcpMenu').hidden) return;
      if ($('mcpSelect').contains(e.target)) return;
      closeSelect();
    });

    document.addEventListener('keydown', function (e) {
      if (e.key === 'Escape' && !$('mcpMenu').hidden) closeSelect();
    });
  }

  function renderMcpAccounts() {
    var menu = $('mcpMenu');
    if (!menu) return;
    if (!state.mcpId && state.accounts.length) state.mcpId = state.accounts[0].id;

    var current = selectedAccount();
    var html = '';
    for (var i = 0; i < state.accounts.length; i++) {
      var a = state.accounts[i];
      var label = a.nickname || a.name || a.appid;
      var selected = current && a.id === current.id;
      html += '<li class="select-option' + (selected ? ' is-selected' : '') + '"' +
        ' role="option" aria-selected="' + (selected ? 'true' : 'false') + '"' +
        ' data-value="' + escapeHtml(a.id) + '">' +
        escapeHtml(label) + (a.enabled ? '' : '（已禁用）') + '</li>';
    }
    menu.innerHTML = html || '<li class="select-option is-empty">暂无账户</li>';
    $('mcpValue').textContent = current
      ? (current.nickname || current.name || current.appid)
      : '暂无账户';
    renderMcpSample();
  }

  function renderMcpSample() {
    var acc = selectedAccount();
    var sample = {
      url: location.origin + '/mcp',
      headers: {
        Authorization: 'Bearer ' + (acc ? acc.token : '<mcp_access_token>')
      },
      disabled: false
    };
    $('mcpSample').textContent = JSON.stringify(sample, null, 2);
  }

  function mcpSnippet(platform) {
    var acc = selectedAccount();
    if (!acc) return '';
    var token = acc.token;
    var endpoint = location.origin + '/mcp';
    var note = '\n\n// 账户：' + (acc.nickname || acc.name) + '（' + acc.appid + '）';

    if (platform === 'codex') {
      return '[mcp_servers.wechat-publisher]\n' +
        'url = "' + endpoint + '"\n' +
        'http_headers = { Authorization = "Bearer ' + token + '" }' + note;
    }

    var config = {
      mcpServers: {
        'wechat-publisher': {
          url: endpoint,
          headers: { Authorization: 'Bearer ' + token },
          disabled: false
        }
      }
    };
    var head = platform === 'trae'
      ? '// 贴到 Trae 的 mcp.json\n'
      : '// 贴到 WorkBuddy 的 MCP 配置\n';
    return head + JSON.stringify(config, null, 2) + note;
  }

  function copyFor(platform, label) {
    var text = mcpSnippet(platform);
    if (!text) { showNotice('先创建一个公众号账户'); return; }
    copyText(text);
    showNotice(label + ' MCP 配置已复制（含当前账户 token）');
  }

  function loadMcpHelp() {
    fetch('/mcp').then(function (r) { return r.json(); }).then(function (data) {
      if (!data.ok || !data.data || !data.data.tools) return;
      var tools = data.data.tools;
      var html = '';
      for (var i = 0; i < tools.length; i++) {
        html += '<li><code>' + escapeHtml(tools[i]) + '</code></li>';
      }
      $('mcpActions').innerHTML = html;
    }).catch(function () {});
  }

  function bindMisc() {
    $('btnCopyIp').addEventListener('click', function () {
      var ip = $('egressIp').getAttribute('data-ip') || '';
      if (!ip) { showNotice('还没拿到出口 IP'); return; }
      copyText(ip);
      showNotice('出口 IP 已复制，去微信开发者平台加白名单');
    });
    $('copyCodex').addEventListener('click', function () { copyFor('codex', 'Codex'); });
    $('copyTrae').addEventListener('click', function () { copyFor('trae', 'Trae'); });
    $('copyWorkBuddy').addEventListener('click', function () { copyFor('workbuddy', 'WorkBuddy'); });
  }

  // ---------- 启动 ----------

  function boot() {
    return api('/api/me').then(function (data) {
      state.user = data.data.user;
      state.entry = data.data.secure_entry;
      $('entryPill').textContent = '/' + state.entry;
      $('userPill').textContent = state.user;
      loadTokenCache();
      return Promise.all([loadAccounts(), loadServerInfo()]);
    });
  }

  function init() {
    bindToolbar();
    bindCreate();
    bindMisc();
    bindConfirm();
    bindSelect();
    loadMcpHelp();
    boot().catch(function (err) { showNotice(err.message); });
  }

  document.addEventListener('DOMContentLoaded', init);
})();
