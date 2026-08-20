/* ==========================================================================
   Inter-Com — chat shell
   Single renderer for lists, overview and message bubbles. First paint comes
   from the bootstrap blob embedded by app.html; every poll tick reuses the
   exact same render path, so there is only one source of truth for markup.
   Real-time is polling (setInterval + fetch) — the project has no WebSockets.
   ========================================================================== */
(function () {
  'use strict';

  var root = document.getElementById('icApp');
  if (!root) return;

  var bootEl = document.getElementById('ic-bootstrap');
  var boot   = bootEl ? JSON.parse(bootEl.textContent) : null;
  if (!boot) return;

  var D = root.dataset;
  var CSRF = (document.querySelector('#icCsrf input[name="csrfmiddlewaretoken"]') || {}).value || '';

  var MSG_POLL_MS  = 3000;
  var LIST_POLL_MS = 10000;
  var GROUP_GAP_MS = 5 * 60 * 1000;

  // ── Small utilities ──────────────────────────────────────────────────────
  function $(sel, ctx) { return (ctx || document).querySelector(sel); }
  function $$(sel, ctx) { return Array.prototype.slice.call((ctx || document).querySelectorAll(sel)); }

  function esc(s) {
    var d = document.createElement('div');
    d.textContent = s == null ? '' : String(s);
    return d.innerHTML;
  }

  /** Turn a "/m/inter_com/chat/0/" style template into a real URL. */
  function u(tpl, id) { return tpl.replace('/0/', '/' + id + '/'); }

  function icons(scope) {
    if (window.feather) window.feather.replace();
    return scope;
  }

  function parseDate(iso) { return iso ? new Date(iso) : null; }

  function pad(n) { return n < 10 ? '0' + n : '' + n; }

  function fmtTime(iso) {
    var d = parseDate(iso);
    if (!d) return '';
    return pad(d.getHours()) + ':' + pad(d.getMinutes());
  }

  function startOfDay(d) { return new Date(d.getFullYear(), d.getMonth(), d.getDate()).getTime(); }

  function fmtDay(iso) {
    var d = parseDate(iso);
    if (!d) return '';
    var today = startOfDay(new Date());
    var day   = startOfDay(d);
    var diff  = Math.round((today - day) / 86400000);
    if (diff === 0) return 'Today';
    if (diff === 1) return 'Yesterday';
    return d.toLocaleDateString(undefined, { day: 'numeric', month: 'long', year: 'numeric' });
  }

  /** Compact stamp for list rows — time today, weekday this week, date beyond. */
  function fmtRel(iso) {
    var d = parseDate(iso);
    if (!d) return '';
    var today = startOfDay(new Date());
    var day   = startOfDay(d);
    var diff  = Math.round((today - day) / 86400000);
    if (diff === 0) return fmtTime(iso);
    if (diff === 1) return 'Yesterday';
    if (diff < 7)   return d.toLocaleDateString(undefined, { weekday: 'short' });
    return pad(d.getDate()) + '/' + pad(d.getMonth() + 1) + '/' + String(d.getFullYear()).slice(2);
  }

  function sameDay(a, b) {
    var da = parseDate(a), db = parseDate(b);
    return !!da && !!db && startOfDay(da) === startOfDay(db);
  }

  function post(url, body) {
    return fetch(url, {
      method: 'POST',
      body: body,
      credentials: 'same-origin',
      headers: { 'X-Requested-With': 'XMLHttpRequest', 'X-CSRFToken': CSRF },
    }).then(function (r) {
      return r.json().catch(function () { return {}; }).then(function (data) {
        if (!r.ok) throw Object.assign(new Error(data.error || 'Request failed'), { data: data });
        return data;
      });
    });
  }

  function getJSON(url) {
    return fetch(url, {
      credentials: 'same-origin',
      headers: { 'X-Requested-With': 'XMLHttpRequest' },
    }).then(function (r) {
      if (!r.ok) throw new Error('HTTP ' + r.status);
      return r.json();
    });
  }

  // ── Shell state ──────────────────────────────────────────────────────────
  var state = {
    tab: boot.active_tab || 'overview',
    sel: { direct: boot.selected_user || null, channel: boot.selected_channel || null },
    filters: { chats: '', channels: '' },
  };

  var els = {
    tabs:        $$('.ic-tab', root),
    panels:      $$('.ic-panel', root),
    contactList: $('#icContactList'),
    channelList: $('#icChannelList'),
    ovAnn:       $('#icOvAnnouncements'),
    ovChats:     $('#icOvChats'),
    ovChannels:  $('#icOvChannels'),
  };

  function panel(name) { return $('.ic-panel[data-panel="' + name + '"]', root); }

  // ── Pane objects ─────────────────────────────────────────────────────────
  function makePane(scope, el) {
    var pane = {
      scope:     scope,
      el:        el,
      empty:     $('[data-role="empty"]', el),
      conv:      $('[data-role="conv"]', el),
      avatar:    $('[data-role="avatar"]', el),
      title:     $('[data-role="title"]', el),
      subtitle:  $('[data-role="subtitle"]', el),
      scroll:    $('[data-role="scroll"]', el),
      list:      $('[data-role="messages"]', el),
      jump:      $('[data-role="jump"]', el),
      jumpCount: $('[data-role="jump-count"]', el),
      join:      $('[data-role="join"]', el),
      composer:  $('[data-role="composer"]', el),
      targetId:  null,   // user id (direct) or channel id (channel)
      convId:    null,   // conversation id, direct only
      msgs:      [],
      byId:      {},
      since:     null,
      atBottom:  true,
      newCount:  0,
      tempSeq:   0,
      canPost:   true,
    };
    if (pane.composer) {
      pane.input    = $('[data-role="input"]', pane.composer);
      pane.file     = $('[data-role="file"]', pane.composer);
      pane.fileChip = $('[data-role="file-chip"]', pane.composer);
      pane.fileName = $('[data-role="file-name"]', pane.composer);
    }
    return pane;
  }

  var panes = {
    direct:  makePane('direct',  $('#icDirectPane')),
    channel: makePane('channel', $('#icChannelPane')),
  };

  // ── Message rendering ────────────────────────────────────────────────────
  function attachmentsHtml(m) {
    if (!m.attachments || !m.attachments.length) return '';
    var kindIcon = {
      image: 'image', pdf: 'file-text', doc: 'file-text',
      sheet: 'grid', archive: 'archive', text: 'file-text', file: 'file',
    };
    var items = m.attachments.map(function (a) {
      if (a.is_image) {
        return '<a href="' + esc(a.url) + '" target="_blank" rel="noopener">' +
                 '<img class="ic-attach-img" src="' + esc(a.url) + '" alt="' + esc(a.name) + '">' +
               '</a>';
      }
      return '<a class="ic-attach-file" href="' + esc(a.url) + '">' +
               '<i data-feather="' + (kindIcon[a.kind] || 'file') + '"></i>' +
               '<span>' +
                 '<span class="ic-attach-name">' + esc(a.name) + '</span>' +
                 (a.size ? '<span class="ic-attach-size"> · ' + esc(a.size) + '</span>' : '') +
               '</span>' +
             '</a>';
    });
    return '<div class="ic-attachments">' + items.join('') + '</div>';
  }

  function actionsHtml(m) {
    if (m.pending || m.is_deleted || !m.is_mine) return '';
    var btns = '';
    if (boot.perms.edit) {
      btns += '<button type="button" class="ic-msg-action" data-act="edit" title="Edit">' +
                '<i data-feather="edit-2"></i></button>';
    }
    if (boot.perms.delete) {
      btns += '<button type="button" class="ic-msg-action danger" data-act="delete" title="Delete">' +
                '<i data-feather="trash-2"></i></button>';
    }
    return btns ? '<div class="ic-msg-actions">' + btns + '</div>' : '';
  }

  function metaHtml(m) {
    var bits = '';
    if (m.is_edited && !m.is_deleted) bits += '<span class="ic-bubble-edited">edited</span>';
    bits += '<span>' + esc(fmtTime(m.created_at)) + '</span>';
    if (m.is_mine && !m.pending) {
      bits += '<span class="ic-tick' + (m.is_read ? ' read' : '') + '">' +
                (m.is_read ? '✓✓' : '✓') + '</span>';
    }
    if (m.pending) bits += '<span class="ic-tick">◷</span>';
    return '<div class="ic-bubble-meta">' + bits + '</div>';
  }

  function bubbleInner(pane, m, showSender) {
    var body;
    if (m.is_deleted) {
      body = '<div class="ic-bubble-text">This message was deleted</div>';
    } else {
      body = (m.content ? '<div class="ic-bubble-text">' + esc(m.content) + '</div>' : '') +
             attachmentsHtml(m);
    }
    var name = '';
    if (showSender && !m.is_mine && pane.scope === 'channel') {
      name = '<span class="ic-bubble-sender" style="color:' + esc(m.sender_color || '#667781') + '">' +
               esc(m.sender_name) + '</span>';
    }
    return actionsHtml(m) + name + body + metaHtml(m);
  }

  function buildNode(pane, m, prev) {
    var grouped = !!prev &&
                  prev.sender_id === m.sender_id &&
                  sameDay(prev.created_at, m.created_at) &&
                  (parseDate(m.created_at) - parseDate(prev.created_at)) < GROUP_GAP_MS;

    var wrap = document.createElement('div');
    wrap.className = 'ic-msg' + (m.is_mine ? ' mine' : '') + (grouped ? ' grouped' : '');
    wrap.dataset.id = m.id;

    var bubble = document.createElement('div');
    bubble.className = 'ic-bubble' +
                       (m.is_deleted ? ' deleted' : '') +
                       (m.pending ? ' pending' : '');
    bubble.innerHTML = bubbleInner(pane, m, !grouped);
    wrap.appendChild(bubble);

    return { wrap: wrap, bubble: bubble, showSender: !grouped };
  }

  function dayDivider(iso) {
    var d = document.createElement('div');
    d.className = 'ic-day';
    d.textContent = fmtDay(iso);
    return d;
  }

  function appendMessage(pane, m) {
    var prev = pane.msgs[pane.msgs.length - 1];
    if (!prev || !sameDay(prev.created_at, m.created_at)) {
      pane.list.appendChild(dayDivider(m.created_at));
    }
    var node = buildNode(pane, m, prev);
    pane.list.appendChild(node.wrap);
    pane.msgs.push(m);
    pane.byId[String(m.id)] = { msg: m, wrap: node.wrap, bubble: node.bubble, showSender: node.showSender };
  }

  function refreshNode(pane, id) {
    var rec = pane.byId[String(id)];
    if (!rec) return;
    rec.bubble.className = 'ic-bubble' +
                           (rec.msg.is_deleted ? ' deleted' : '') +
                           (rec.msg.pending ? ' pending' : '');
    rec.bubble.innerHTML = bubbleInner(pane, rec.msg, rec.showSender);
    icons();
  }

  function rerender(pane) {
    var keepTop = pane.scroll.scrollTop;
    pane.list.innerHTML = '';
    var all = pane.msgs.slice().sort(function (a, b) {
      return parseDate(a.created_at) - parseDate(b.created_at);
    });
    pane.msgs = [];
    pane.byId = {};
    all.forEach(function (m) { appendMessage(pane, m); });
    icons();
    pane.scroll.scrollTop = pane.atBottom ? pane.scroll.scrollHeight : keepTop;
  }

  /** Insert or update one message. Returns 'append' | 'update' | 'insert'. */
  function upsert(pane, m) {
    var key = String(m.id);
    var rec = pane.byId[key];
    if (rec) {
      rec.msg = m;
      refreshNode(pane, m.id);
      return 'update';
    }
    var last = pane.msgs[pane.msgs.length - 1];
    if (last && parseDate(last.created_at) > parseDate(m.created_at)) {
      // Out of order — rare; rebuild so dividers and grouping stay correct.
      pane.msgs.push(m);
      return 'insert';
    }
    appendMessage(pane, m);
    return 'append';
  }

  function applyMessages(pane, list) {
    var appended = 0, reorder = false;
    list.forEach(function (m) {
      var how = upsert(pane, m);
      if (how === 'insert') reorder = true;
      if (how === 'append' && !m.is_mine) appended++;
    });
    if (reorder) rerender(pane);
    icons();

    if (pane.atBottom) {
      scrollToBottom(pane);
    } else if (appended) {
      pane.newCount += appended;
      showJump(pane);
    }
  }

  // ── Scroll helpers ───────────────────────────────────────────────────────
  function scrollToBottom(pane, instant) {
    var prevBehavior = pane.scroll.style.scrollBehavior;
    if (instant) pane.scroll.style.scrollBehavior = 'auto';
    pane.scroll.scrollTop = pane.scroll.scrollHeight;
    if (instant) pane.scroll.style.scrollBehavior = prevBehavior;
    pane.atBottom = true;
    pane.newCount = 0;
    hideJump(pane);
  }

  function showJump(pane) {
    if (!pane.jump) return;
    pane.jump.classList.remove('hidden');
    if (pane.jumpCount) pane.jumpCount.textContent = pane.newCount ? String(pane.newCount) : '';
    icons();
  }

  function hideJump(pane) {
    if (pane.jump) pane.jump.classList.add('hidden');
  }

  ['direct', 'channel'].forEach(function (scope) {
    var pane = panes[scope];
    pane.scroll.addEventListener('scroll', function () {
      var gap = pane.scroll.scrollHeight - pane.scroll.scrollTop - pane.scroll.clientHeight;
      pane.atBottom = gap < 60;
      if (pane.atBottom) { pane.newCount = 0; hideJump(pane); }
    });
    if (pane.jump) {
      pane.jump.addEventListener('click', function () { scrollToBottom(pane); });
    }
  });

  // ── Loading a conversation ───────────────────────────────────────────────
  function messagesUrl(pane) {
    if (pane.scope === 'direct') {
      return pane.convId ? u(D.urlApiMessages, pane.convId) : null;
    }
    return pane.targetId ? u(D.urlApiChannelMessages, pane.targetId) : null;
  }

  function resetPane(pane) {
    pane.msgs = [];
    pane.byId = {};
    pane.since = null;
    pane.atBottom = true;
    pane.newCount = 0;
    pane.list.innerHTML = '';
    hideJump(pane);
  }

  function loadMessages(pane) {
    var url = messagesUrl(pane);
    if (!url) return Promise.resolve();
    var token = pane.targetId;
    return getJSON(url).then(function (data) {
      if (pane.targetId !== token) return;          // selection changed mid-flight
      pane.since = data.server_time || null;
      applyMessages(pane, data.messages || []);
      scrollToBottom(pane, true);
    }).catch(function () { /* transient — the next tick retries */ });
  }

  function pollMessages(pane) {
    if (document.hidden) return;
    var url = messagesUrl(pane);
    if (!url || !pane.since) return;
    var token = pane.targetId;
    getJSON(url + '?since=' + encodeURIComponent(pane.since)).then(function (data) {
      if (pane.targetId !== token) return;
      pane.since = data.server_time || pane.since;
      if (data.messages && data.messages.length) applyMessages(pane, data.messages);
    }).catch(function () { /* silent */ });
  }

  // ── Composer ─────────────────────────────────────────────────────────────
  function draftKey(pane) { return 'ic-draft-' + pane.scope + '-' + pane.targetId; }

  function saveDraft(pane) {
    if (!pane.input || !pane.targetId) return;
    try {
      var v = pane.input.value;
      if (v) localStorage.setItem(draftKey(pane), v);
      else   localStorage.removeItem(draftKey(pane));
    } catch (e) { /* storage disabled */ }
  }

  function loadDraft(pane) {
    if (!pane.input) return;
    var v = '';
    try { v = localStorage.getItem(draftKey(pane)) || ''; } catch (e) { v = ''; }
    pane.input.value = v;
    autoGrow(pane.input);
  }

  function autoGrow(ta) {
    if (!ta) return;
    ta.style.height = 'auto';
    ta.style.height = Math.min(ta.scrollHeight, 132) + 'px';
  }

  function clearFile(pane) {
    if (!pane.file) return;
    pane.file.value = '';
    if (pane.fileChip) pane.fileChip.classList.add('hidden');
  }

  function sendUrl(pane) {
    return pane.scope === 'direct'
      ? u(D.urlSendDirect, pane.targetId)
      : u(D.urlSendChannel, pane.targetId);
  }

  function submitMessage(pane) {
    if (!pane.composer || !pane.targetId || !pane.canPost) return;

    var content = (pane.input.value || '').trim();
    var file    = pane.file && pane.file.files.length ? pane.file.files[0] : null;
    if (!content && !file) return;

    var temp = {
      id: 'tmp-' + (++pane.tempSeq),
      sender_id: boot.me.id,
      sender_name: boot.me.username,
      sender_color: boot.me.color,
      content: content,
      is_edited: false,
      is_deleted: false,
      is_mine: true,
      is_read: false,
      pending: true,
      created_at: new Date().toISOString(),
      attachments: [],
    };
    appendMessage(pane, temp);
    icons();
    scrollToBottom(pane);

    var body = new FormData();
    body.append('content', content);
    if (file) body.append('attachment', file);

    pane.input.value = '';
    autoGrow(pane.input);
    saveDraft(pane);
    clearFile(pane);

    post(sendUrl(pane), body).then(function (data) {
      if (pane.scope === 'direct' && data.conversation_id && !pane.convId) {
        pane.convId = data.conversation_id;
      }
      // Swap the optimistic bubble for the server's version.
      var rec = pane.byId[String(temp.id)];
      if (rec) {
        rec.wrap.remove();
        delete pane.byId[String(temp.id)];
        pane.msgs = pane.msgs.filter(function (m) { return m.id !== temp.id; });
      }
      if (data.message) {
        upsert(pane, data.message);
        icons();
        scrollToBottom(pane);
      }
      if (!pane.since) loadMessages(pane);
      refreshLists();
    }).catch(function (err) {
      var rec = pane.byId[String(temp.id)];
      if (rec) {
        rec.msg.content = (content || '(attachment)') + '  — not sent';
        rec.msg.pending = false;
        refreshNode(pane, temp.id);
      }
      if (err && err.message) console.warn('Inter-Com send failed:', err.message);
    });
  }

  ['direct', 'channel'].forEach(function (scope) {
    var pane = panes[scope];
    if (!pane.composer) return;

    pane.composer.addEventListener('submit', function (e) {
      e.preventDefault();
      submitMessage(pane);
    });

    pane.input.addEventListener('keydown', function (e) {
      if (e.key === 'Enter' && !e.shiftKey) {
        e.preventDefault();
        submitMessage(pane);
      }
    });

    pane.input.addEventListener('input', function () {
      autoGrow(pane.input);
      saveDraft(pane);
    });

    if (pane.file) {
      pane.file.addEventListener('change', function () {
        if (pane.file.files.length) {
          pane.fileName.textContent = pane.file.files[0].name;
          pane.fileChip.classList.remove('hidden');
          icons();
        } else {
          pane.fileChip.classList.add('hidden');
        }
      });
      var clearBtn = $('[data-role="file-clear"]', pane.composer);
      if (clearBtn) clearBtn.addEventListener('click', function () { clearFile(pane); });
    }
  });

  // ── Inline edit / delete ─────────────────────────────────────────────────
  function startEdit(pane, id) {
    var rec = pane.byId[String(id)];
    if (!rec || rec.msg.is_deleted) return;

    var original = rec.msg.content;
    rec.bubble.innerHTML =
      '<div class="ic-edit-box">' +
        '<textarea rows="2"></textarea>' +
        '<div class="ic-edit-hint">Enter to save · Esc to cancel</div>' +
      '</div>';

    var ta = $('textarea', rec.bubble);
    ta.value = original;
    ta.focus();
    ta.setSelectionRange(ta.value.length, ta.value.length);
    autoGrow(ta);

    ta.addEventListener('input', function () { autoGrow(ta); });
    ta.addEventListener('keydown', function (e) {
      if (e.key === 'Escape') {
        e.preventDefault();
        refreshNode(pane, id);
        return;
      }
      if (e.key === 'Enter' && !e.shiftKey) {
        e.preventDefault();
        var value = ta.value.trim();
        if (!value || value === original) { refreshNode(pane, id); return; }

        var body = new FormData();
        body.append('content', value);
        post(u(D.urlEdit, id), body).then(function (data) {
          rec.msg.content   = data.content != null ? data.content : value;
          rec.msg.is_edited = true;
          refreshNode(pane, id);
          refreshLists();
        }).catch(function () {
          refreshNode(pane, id);
        });
      }
    });
  }

  function removeMessage(pane, id) {
    if (!window.confirm('Delete this message for everyone?')) return;
    var rec = pane.byId[String(id)];
    if (!rec) return;
    post(u(D.urlDelete, id), new FormData()).then(function () {
      rec.msg.is_deleted = true;
      rec.msg.content    = '[Deleted]';
      refreshNode(pane, id);
      refreshLists();
    }).catch(function () { /* leave the bubble as-is */ });
  }

  ['direct', 'channel'].forEach(function (scope) {
    var pane = panes[scope];
    pane.list.addEventListener('click', function (e) {
      var btn = e.target.closest('.ic-msg-action');
      if (!btn) return;
      var wrap = btn.closest('.ic-msg');
      if (!wrap) return;
      var id = wrap.dataset.id;
      if (btn.dataset.act === 'edit') startEdit(pane, id);
      else if (btn.dataset.act === 'delete') removeMessage(pane, id);
    });
  });

  // ── Selection ────────────────────────────────────────────────────────────
  function findContact(id) {
    return boot.contacts.filter(function (c) { return c.id === Number(id); })[0] || null;
  }

  function findChannel(id) {
    return boot.channels.filter(function (c) { return c.id === Number(id); })[0] || null;
  }

  function showConv(pane, on) {
    pane.empty.hidden = on;
    pane.conv.hidden  = !on;
  }

  function markPaneOpen(tab, open) {
    var p = panel(tab);
    if (p) p.classList.toggle('pane-open', !!open);
  }

  function selectContact(id, push) {
    var contact = findContact(id);
    if (!contact) return;
    var pane = panes.direct;

    if (pane.targetId) saveDraft(pane);
    state.sel.direct = contact.id;
    pane.targetId = contact.id;
    pane.convId   = contact.conversation_id;
    pane.canPost  = true;

    pane.avatar.textContent      = contact.initial;
    pane.avatar.style.background = contact.color;
    pane.title.textContent       = contact.username;
    pane.subtitle.textContent    = contact.role || '';

    resetPane(pane);
    showConv(pane, true);
    markPaneOpen('chats', true);
    if (pane.composer) pane.composer.classList.remove('hidden');
    loadDraft(pane);
    icons();

    contact.unread = 0;
    renderContacts();
    renderBadges();

    loadMessages(pane);
    if (push !== false) pushUrl();
  }

  function selectChannel(id, push) {
    var ch = findChannel(id);
    if (!ch) return;
    var pane = panes.channel;

    if (pane.targetId) saveDraft(pane);
    state.sel.channel = ch.id;
    pane.targetId = ch.id;
    pane.convId   = null;
    pane.canPost  = !!ch.is_member;

    pane.avatar.textContent      = '#';
    pane.avatar.style.background = ch.color;
    pane.title.textContent       = ch.name;
    pane.subtitle.textContent    =
      ch.member_count + (ch.member_count === 1 ? ' member' : ' members') +
      (ch.description ? ' · ' + ch.description : '');

    resetPane(pane);
    showConv(pane, true);
    markPaneOpen('channels', true);

    if (pane.join) pane.join.classList.toggle('hidden', !!ch.is_member);
    if (pane.composer) pane.composer.classList.toggle('hidden', !ch.is_member);
    loadDraft(pane);
    icons();

    ch.unread = 0;
    renderChannels();
    renderBadges();

    loadMessages(pane);
    if (push !== false) pushUrl();
  }

  function clearSelection(scope) {
    var pane = panes[scope];
    pane.targetId = null;
    pane.convId   = null;
    resetPane(pane);
    showConv(pane, false);
    markPaneOpen(scope === 'direct' ? 'chats' : 'channels', false);
    if (scope === 'direct') state.sel.direct = null;
    else state.sel.channel = null;
  }

  $$('[data-role="back"]', root).forEach(function (btn) {
    btn.addEventListener('click', function () {
      var pane = btn.closest('.ic-pane');
      markPaneOpen(pane.id === 'icDirectPane' ? 'chats' : 'channels', false);
    });
  });

  // Join a public channel straight from the pane.
  var joinBtn = $('[data-role="join-btn"]', panes.channel.el);
  if (joinBtn) {
    joinBtn.addEventListener('click', function () {
      var id = panes.channel.targetId;
      if (!id) return;
      joinBtn.disabled = true;
      post(u(D.urlJoinChannel, id), new FormData()).then(function () {
        var ch = findChannel(id);
        if (ch) { ch.is_member = true; ch.member_count += 1; }
        joinBtn.disabled = false;
        selectChannel(id, false);
        refreshLists();
      }).catch(function () { joinBtn.disabled = false; });
    });
  }

  // ── List rendering ───────────────────────────────────────────────────────
  function avatarHtml(initial, color, extraClass) {
    return '<div class="ic-avatar ' + (extraClass || '') + '" style="background:' + esc(color) + '">' +
             esc(initial) + '</div>';
  }

  function rowHtml(opts) {
    return '<button type="button" class="ic-row' + (opts.active ? ' active' : '') + '" ' +
             'data-id="' + esc(opts.id) + '">' +
             avatarHtml(opts.initial, opts.color) +
             '<div class="ic-row-body">' +
               '<div class="ic-row-top">' +
                 '<span class="ic-row-name">' + esc(opts.name) + '</span>' +
                 (opts.time ? '<span class="ic-row-time">' + esc(opts.time) + '</span>' : '') +
               '</div>' +
               '<div class="ic-row-bottom">' +
                 '<span class="ic-row-preview">' + esc(opts.preview || '') + '</span>' +
                 (opts.tag ? '<span class="ic-row-tag">' + esc(opts.tag) + '</span>' : '') +
                 (opts.unread ? '<span class="ic-row-badge">' + esc(opts.unread) + '</span>' : '') +
               '</div>' +
             '</div>' +
           '</button>';
  }

  function matches(text, q) {
    return !q || String(text || '').toLowerCase().indexOf(q) !== -1;
  }

  function renderContacts() {
    var q = state.filters.chats;
    var rows = boot.contacts.filter(function (c) {
      return matches(c.username, q) || matches(c.role, q);
    });
    els.contactList.innerHTML = rows.length
      ? rows.map(function (c) {
          return rowHtml({
            id: c.id, name: c.username, initial: c.initial, color: c.color,
            preview: c.last_message ? (c.last_mine ? 'You: ' : '') + c.last_message : c.role,
            time: fmtRel(c.last_at), unread: c.unread, active: state.sel.direct === c.id,
          });
        }).join('')
      : '<div class="ic-list-empty">No people match that search.</div>';
  }

  function renderChannels() {
    var q = state.filters.channels;
    var rows = boot.channels.filter(function (c) {
      return matches(c.name, q) || matches(c.description, q);
    });
    els.channelList.innerHTML = rows.length
      ? rows.map(function (c) {
          return rowHtml({
            id: c.id, name: '# ' + c.name, initial: '#', color: c.color,
            preview: c.last_message || c.description || 'No messages yet',
            time: fmtRel(c.last_at), unread: c.unread,
            tag: c.is_member ? (c.type !== 'public' ? c.type : '') : 'join',
            active: state.sel.channel === c.id,
          });
        }).join('')
      : '<div class="ic-list-empty">No channels match that search.</div>';
  }

  function renderOverview() {
    els.ovAnn.innerHTML = boot.announcements.length
      ? boot.announcements.map(function (a) {
          return '<div class="ic-ov-item" style="cursor:default">' +
                   avatarHtml(a.sender_initial, a.sender_color, 'ic-avatar-sm') +
                   '<div class="ic-ov-body">' +
                     '<div class="ic-ov-title">' + esc(a.sender_name) +
                       '<span class="ic-ov-time">' + esc(fmtRel(a.created_at)) + '</span>' +
                     '</div>' +
                     '<div class="ic-ov-text multiline">' + esc(a.content) + '</div>' +
                   '</div>' +
                 '</div>';
        }).join('')
      : '<div class="ic-list-empty">No announcements yet.</div>';

    var recentChats = boot.contacts.filter(function (c) { return c.last_at; }).slice(0, 8);
    els.ovChats.innerHTML = recentChats.length
      ? recentChats.map(function (c) {
          return '<button type="button" class="ic-ov-item" data-goto="chat" data-id="' + c.id + '">' +
                   avatarHtml(c.initial, c.color, 'ic-avatar-sm') +
                   '<div class="ic-ov-body">' +
                     '<div class="ic-ov-title">' + esc(c.username) +
                       (c.unread ? ' <span class="ic-row-badge">' + esc(c.unread) + '</span>' : '') +
                       '<span class="ic-ov-time">' + esc(fmtRel(c.last_at)) + '</span>' +
                     '</div>' +
                     '<div class="ic-ov-text">' +
                       esc((c.last_mine ? 'You: ' : '') + c.last_message) + '</div>' +
                   '</div>' +
                 '</button>';
        }).join('')
      : '<div class="ic-list-empty">No conversations yet.</div>';

    var recentChannels = boot.channels.filter(function (c) { return c.last_at; }).slice(0, 8);
    els.ovChannels.innerHTML = recentChannels.length
      ? recentChannels.map(function (c) {
          return '<button type="button" class="ic-ov-item" data-goto="channel" data-id="' + c.id + '">' +
                   avatarHtml('#', c.color, 'ic-avatar-sm') +
                   '<div class="ic-ov-body">' +
                     '<div class="ic-ov-title">' + esc(c.name) +
                       (c.unread ? ' <span class="ic-row-badge">' + esc(c.unread) + '</span>' : '') +
                       '<span class="ic-ov-time">' + esc(fmtRel(c.last_at)) + '</span>' +
                     '</div>' +
                     '<div class="ic-ov-text">' + esc(c.last_message) + '</div>' +
                   '</div>' +
                 '</button>';
        }).join('')
      : '<div class="ic-list-empty">No channel activity yet.</div>';

    icons();
  }

  function renderBadges() {
    [['chats', boot.unread_direct], ['channels', boot.unread_channel]].forEach(function (pair) {
      var el = $('[data-badge="' + pair[0] + '"]', root);
      if (!el) return;
      el.textContent = pair[1] > 99 ? '99+' : String(pair[1] || 0);
      el.classList.toggle('hidden', !pair[1]);
    });
  }

  function renderAll() {
    renderContacts();
    renderChannels();
    renderOverview();
    renderBadges();
    icons();
  }

  els.contactList.addEventListener('click', function (e) {
    var row = e.target.closest('.ic-row');
    if (row) selectContact(row.dataset.id);
  });

  els.channelList.addEventListener('click', function (e) {
    var row = e.target.closest('.ic-row');
    if (row) selectChannel(row.dataset.id);
  });

  root.addEventListener('click', function (e) {
    var go = e.target.closest('[data-goto]');
    if (!go) return;
    if (go.dataset.goto === 'chat') { setTab('chats'); selectContact(go.dataset.id); }
    else { setTab('channels'); selectChannel(go.dataset.id); }
  });

  $$('[data-goto-tab]', root).forEach(function (btn) {
    btn.addEventListener('click', function () { setTab(btn.dataset.gotoTab); });
  });

  // ── Search boxes ─────────────────────────────────────────────────────────
  var searchContacts = $('#icSearchContacts');
  if (searchContacts) {
    searchContacts.addEventListener('input', function () {
      state.filters.chats = searchContacts.value.trim().toLowerCase();
      renderContacts();
    });
  }

  var searchChannels = $('#icSearchChannels');
  if (searchChannels) {
    searchChannels.addEventListener('input', function () {
      state.filters.channels = searchChannels.value.trim().toLowerCase();
      renderChannels();
    });
  }

  // ── Tabs and history ─────────────────────────────────────────────────────
  function currentUrl() {
    if (state.tab === 'chats') {
      return state.sel.direct ? u(D.urlChat, state.sel.direct) : D.urlUsers;
    }
    if (state.tab === 'channels') {
      return state.sel.channel ? u(D.urlChannel, state.sel.channel) : D.urlChannelsList;
    }
    return D.urlIndex;
  }

  function pushUrl(replace) {
    var url = currentUrl();
    var snapshot = { tab: state.tab, direct: state.sel.direct, channel: state.sel.channel };
    if (replace) history.replaceState(snapshot, '', url);
    else if (location.pathname !== url) history.pushState(snapshot, '', url);
    else history.replaceState(snapshot, '', url);
  }

  function setTab(name, push) {
    state.tab = name;
    els.tabs.forEach(function (t) { t.classList.toggle('active', t.dataset.tab === name); });
    els.panels.forEach(function (p) { p.classList.toggle('active', p.dataset.panel === name); });
    icons();
    if (push !== false) pushUrl();
  }

  els.tabs.forEach(function (t) {
    t.addEventListener('click', function () { setTab(t.dataset.tab); });
  });

  window.addEventListener('popstate', function (e) {
    var s = e.state;
    if (!s) { s = routeFromPath(location.pathname); }
    setTab(s.tab || 'overview', false);
    if (s.tab === 'chats') {
      if (s.direct) selectContact(s.direct, false); else clearSelection('direct');
    } else if (s.tab === 'channels') {
      if (s.channel) selectChannel(s.channel, false); else clearSelection('channel');
    }
  });

  function routeFromPath(path) {
    var m;
    if ((m = path.match(/\/chat\/(\d+)\//)))    return { tab: 'chats',    direct: Number(m[1]) };
    if ((m = path.match(/\/channel\/(\d+)\//))) return { tab: 'channels', channel: Number(m[1]) };
    if (/\/users\/$/.test(path))                return { tab: 'chats' };
    if (/\/channels\/$/.test(path))             return { tab: 'channels' };
    return { tab: 'overview' };
  }

  // ── Modals ───────────────────────────────────────────────────────────────
  function openModal(id) {
    var m = document.getElementById(id);
    if (!m) return;
    m.hidden = false;
    icons();
    var first = m.querySelector('input, textarea');
    if (first) first.focus();
  }

  function closeModals() {
    $$('.ic-modal').forEach(function (m) { m.hidden = true; });
  }

  $$('.ic-modal').forEach(function (m) {
    m.addEventListener('click', function (e) {
      if (e.target === m || e.target.closest('.ic-modal-close')) closeModals();
    });
  });

  document.addEventListener('keydown', function (e) {
    if (e.key === 'Escape') closeModals();
  });

  var newBtn  = $('#icNewBtn');
  var newMenu = $('#icNewMenu');
  if (newBtn && newMenu) {
    newBtn.addEventListener('click', function (e) {
      e.stopPropagation();
      newMenu.classList.toggle('open');
    });
    document.addEventListener('click', function () { newMenu.classList.remove('open'); });
  }

  root.addEventListener('click', function (e) {
    var btn = e.target.closest('[data-action]');
    if (!btn) return;
    var action = btn.dataset.action;
    if (newMenu) newMenu.classList.remove('open');
    if (action === 'new-chat')         { renderPicker(''); openModal('icModalChat'); }
    else if (action === 'new-channel') { openModal('icModalChannel'); }
    else if (action === 'new-announcement') { openModal('icModalAnnouncement'); }
  });

  // ── "Start a chat" picker ────────────────────────────────────────────────
  var pickerList   = $('#icPickerList');
  var pickerSearch = $('#icPickerSearch');

  function renderPicker(q) {
    if (!pickerList) return;
    var needle = (q || '').toLowerCase();
    var rows = boot.contacts.filter(function (c) {
      return matches(c.username, needle) || matches(c.role, needle);
    }).slice(0, 40);

    if (rows.length) {
      pickerList.innerHTML = rows.map(function (c) {
        return rowHtml({ id: c.id, name: c.username, initial: c.initial,
                         color: c.color, preview: c.role });
      }).join('');
      icons();
      return;
    }

    // Nothing local — ask the server in case the directory is larger than the
    // bootstrap slice we were given.
    if (needle.length >= 2) {
      getJSON(D.urlApiSearch + '?q=' + encodeURIComponent(needle)).then(function (data) {
        pickerList.innerHTML = (data.users || []).length
          ? data.users.map(function (usr) {
              return rowHtml({
                id: usr.id, name: usr.username, initial: usr.username.charAt(0).toUpperCase(),
                color: '#667781', preview: usr.email || '',
              });
            }).join('')
          : '<div class="ic-list-empty">No colleagues match that search.</div>';
        icons();
      }).catch(function () {
        pickerList.innerHTML = '<div class="ic-list-empty">Search failed. Try again.</div>';
      });
    } else {
      pickerList.innerHTML = '<div class="ic-list-empty">No colleagues match that search.</div>';
    }
  }

  if (pickerSearch) {
    pickerSearch.addEventListener('input', function () { renderPicker(pickerSearch.value.trim()); });
  }

  if (pickerList) {
    pickerList.addEventListener('click', function (e) {
      var row = e.target.closest('.ic-row');
      if (!row) return;
      closeModals();
      setTab('chats');
      if (findContact(row.dataset.id)) {
        selectContact(row.dataset.id);
      } else {
        // Outside the bootstrap slice — a cold load resolves it server-side.
        window.location.href = u(D.urlChat, row.dataset.id);
      }
    });
  }

  // ── List / overview polling ──────────────────────────────────────────────
  function refreshLists() {
    if (document.hidden) return;
    getJSON(D.urlApiOverview).then(function (data) {
      // Keep our own navigation state — the API always answers from a fresh
      // "overview" perspective and knows nothing about the open pane.
      boot.contacts       = data.contacts;
      boot.channels       = data.channels;
      boot.announcements  = data.announcements;
      boot.unread_direct  = data.unread_direct;
      boot.unread_channel = data.unread_channel;

      // The open conversation is being read right now, so its badge is stale.
      if (state.sel.direct) {
        var c = findContact(state.sel.direct);
        if (c) { boot.unread_direct -= c.unread; c.unread = 0; }
        if (c && !panes.direct.convId) panes.direct.convId = c.conversation_id;
      }
      if (state.sel.channel) {
        var ch = findChannel(state.sel.channel);
        if (ch) { boot.unread_channel -= ch.unread; ch.unread = 0; }
      }
      renderAll();
    }).catch(function () { /* silent */ });
  }

  // ── Boot ─────────────────────────────────────────────────────────────────
  renderAll();
  setTab(state.tab, false);

  if (state.sel.direct)  selectContact(state.sel.direct, false);
  if (state.sel.channel) selectChannel(state.sel.channel, false);
  pushUrl(true);

  if (D.openModal === 'channel')           openModal('icModalChannel');
  else if (D.openModal === 'announcement') openModal('icModalAnnouncement');

  setInterval(function () {
    if (document.hidden) return;
    if (state.tab === 'chats')         pollMessages(panes.direct);
    else if (state.tab === 'channels') pollMessages(panes.channel);
  }, MSG_POLL_MS);

  setInterval(refreshLists, LIST_POLL_MS);

  document.addEventListener('visibilitychange', function () {
    if (document.hidden) return;
    refreshLists();
    if (state.tab === 'chats')         pollMessages(panes.direct);
    else if (state.tab === 'channels') pollMessages(panes.channel);
  });

  icons();
})();
