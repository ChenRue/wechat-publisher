(function () {
  'use strict';

  var form = document.getElementById('loginForm');
  var userEl = document.getElementById('loginUser');
  var passEl = document.getElementById('loginPass');
  var btn = document.getElementById('loginBtn');
  var errEl = document.getElementById('loginError');

  function showError(msg) {
    errEl.textContent = msg;
    errEl.hidden = false;
  }

  form.addEventListener('submit', function (ev) {
    ev.preventDefault();
    errEl.hidden = true;

    var username = userEl.value.trim();
    var password = passEl.value;
    if (!username || !password) {
      showError('账户和密码都要填');
      return;
    }

    btn.disabled = true;
    btn.textContent = '登录中…';

    fetch('/api/login', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ username: username, password: password })
    })
      .then(function (resp) {
        return resp.json().catch(function () { return {}; });
      })
      .then(function (data) {
        if (!data.ok) {
          showError(data.error || '登录失败');
          btn.disabled = false;
          btn.textContent = '登录';
          return;
        }
        // 登录成功后控制台回到根路径
        window.location.href = '/';
      })
      .catch(function () {
        showError('网络异常，请重试');
        btn.disabled = false;
        btn.textContent = '登录';
      });
  });
})();
