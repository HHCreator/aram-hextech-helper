/*
 * 下载页的脚本，不用任何外部库：
 * - 显示最新版本：先用 tools/build_site.py 写进网页的版本信息（release-data），打开网页后再问一次 GitHub，
 *   有更新的就换上（GitHub 的接口连不上时就用写好的）；
 * - 中文 / English：语言在 index.html 的 <head> 里就定好了（?lang=en、上次选的、浏览器语言），这里换属性和下拉选项；
 * - 反馈表单：拼成 GitHub“新建 Issue”的链接（.github/ISSUE_TEMPLATE/bug_report.yml），在新标签页打开。
 * 没有脚本时网页也能用：下载按钮指向 Releases 页，表单由浏览器直接提交到 GitHub。
 */
(function () {
  'use strict';

  const REPO_URL = 'https://github.com/HHCreator/aram-hextech-helper';
  const API_LATEST = 'https://api.github.com/repos/HHCreator/aram-hextech-helper/releases/latest';
  const ZIP_RE = /^AramHexHelper-.+-win64\.zip$/;
  // GitHub 的链接太长会打不开（414），超过这个长度就把长的那几栏截短，完整内容放进剪贴板
  const MAX_URL = 7000;
  const LONG_FIELDS = ['what-happened', 'steps'];

  const TEXT = {
    zh: {
      pageTitle: '海克斯大乱斗助手 · 下载',
      download: (tag) => `下载 ${tag}`,
      downloadLatest: '下载最新版',
      published: (date) => `${date}发布`,
      requirement: 'Windows 10 / 11（64 位）',
      whatsNew: (tag) => `${tag} 更新了什么`,
      copied: '已复制 ✓',
      opened: '已在新标签页打开 GitHub：登录后把诊断文件拖进“诊断文件和截图”一栏，再点 Create 提交。',
      tooLong: '内容太长，链接里只带了前面一部分，后面的请在 GitHub 页面里补上。',
      tooLongCopied: '内容太长，链接里只带了前面一部分；完整内容已经复制，可以在 GitHub 页面里粘贴（Ctrl+V）。',
      cut: '……（太长了，后面没带过来）',
      whatLabel: '出了什么问题',
      stepsLabel: '什么时候出现',
    },
    en: {
      pageTitle: 'ARAM Mayhem Helper · Download',
      download: (tag) => `Download ${tag}`,
      downloadLatest: 'Download the latest version',
      published: (date) => `released ${date}`,
      requirement: 'Windows 10 / 11 (64-bit)',
      whatsNew: (tag) => `What's new in ${tag}`,
      copied: 'Copied ✓',
      opened: 'GitHub opened in a new tab: sign in, drag the diagnostics file into "Diagnostics and screenshots", then click Create.',
      tooLong: 'Too long for a link, so only the beginning was filled in. Please add the rest on the GitHub page.',
      tooLongCopied: 'Too long for a link, so only the beginning was filled in. The full text is on your clipboard: paste it (Ctrl+V) on the GitHub page.',
      cut: '… (too long, the rest was cut)',
      whatLabel: 'What happened',
      stepsLabel: 'When does it happen',
    },
  };

  const $ = (sel) => document.querySelector(sel);
  const $$ = (sel) => Array.from(document.querySelectorAll(sel));

  let lang = document.documentElement.lang === 'en' ? 'en' : 'zh';
  let release = readBaked();

  function t(key, ...args) {
    const value = TEXT[lang][key];
    return typeof value === 'function' ? value(...args) : value;
  }

  // ---- 版本信息 ----------------------------------------------------------

  function readBaked() {
    try {
      return JSON.parse($('#release-data').textContent || 'null');
    } catch (e) {
      return null;
    }
  }

  /* GitHub API releases/latest 的回复 → 网页用的几项（和 tools/build_site.py 的 release_info() 一样） */
  function fromApi(json) {
    if (!json || !json.tag_name) return null;
    const asset = (json.assets || []).find((a) => ZIP_RE.test(a.name));
    const digest = (asset && asset.digest) || '';
    return {
      tag: json.tag_name,
      published_at: json.published_at || '',
      html_url: json.html_url || '',
      notes_html: json.body_html || '',
      asset: asset ? {
        name: asset.name,
        url: asset.browser_download_url,
        size: asset.size,
        sha256: digest.startsWith('sha256:') ? digest.slice(7) : '',
      } : null,
      versions: [json.tag_name],
    };
  }

  function formatDate(iso) {
    const date = new Date(iso);
    if (!iso || isNaN(date)) return '';
    return new Intl.DateTimeFormat(lang === 'en' ? 'en-US' : 'zh-CN',
      { year: 'numeric', month: 'short', day: 'numeric' }).format(date);
  }

  function formatSize(bytes) {
    return bytes ? `${Math.round(bytes / 1048576)} MB` : '';
  }

  function renderRelease() {
    const r = release;
    const asset = r && r.asset;
    const button = $('#dl-btn');
    if (asset) {
      button.href = asset.url;
      $('#dl-text').textContent = t('download', r.tag);
      const date = formatDate(r.published_at);
      $('#dl-meta').textContent = [r.tag, date && t('published', date), formatSize(asset.size), t('requirement')]
        .filter(Boolean).join(' · ');
      $$('.zip-name').forEach((el) => { el.textContent = asset.name; });
    } else {
      button.href = `${REPO_URL}/releases/latest`;
      $('#dl-text').textContent = t('downloadLatest');
      $('#dl-meta').textContent = t('requirement');
    }
    $('#notes-link').href = (r && r.html_url) || `${REPO_URL}/releases/latest`;

    const sha = asset && asset.sha256;
    $('#sha-box').hidden = !sha;
    $('#sha256').textContent = sha || '';

    const notes = $('#notes');
    notes.hidden = !(r && r.notes_html);
    if (r && r.notes_html) {
      $('#notes-summary').textContent = t('whatsNew', r.tag);
      const body = $('#notes-body');
      if (body.dataset.tag !== r.tag) {
        body.innerHTML = r.notes_html;   // GitHub 已经把发布说明转成了安全的 HTML
        body.dataset.tag = r.tag;
      }
    }

    const list = $('#versions');
    const versions = (r && r.versions) || [];
    if (list.dataset.versions !== versions.join(',')) {
      list.replaceChildren(...versions.map((v) => {
        const option = document.createElement('option');
        option.value = v;
        return option;
      }));
      list.dataset.versions = versions.join(',');
    }
  }

  /* 网页是发布新版本时生成的；万一没来得及重新生成，问一下 GitHub 现在最新的是哪个版本 */
  async function refreshFromGitHub() {
    try {
      const response = await fetch(API_LATEST, { headers: { Accept: 'application/vnd.github.html+json' } });
      if (!response.ok) return;
      const live = fromApi(await response.json());
      if (!live || !live.asset) return;
      if (release && release.asset && release.tag === live.tag && release.asset.url === live.asset.url &&
          release.notes_html === live.notes_html) return;
      live.versions = [live.tag].concat(((release && release.versions) || []).filter((v) => v !== live.tag));
      release = live;
      renderRelease();
    } catch (e) {
      // 连不上 GitHub 的接口：用网页里写好的版本信息
    }
  }

  // ---- 语言 --------------------------------------------------------------

  const ATTRS = ['placeholder', 'alt', 'src', 'href', 'title', 'aria-label'];

  function setLanguage(next, remember) {
    lang = next === 'en' ? 'en' : 'zh';
    document.documentElement.lang = lang === 'en' ? 'en' : 'zh-CN';
    document.title = t('pageTitle');
    ATTRS.forEach((attr) => {
      $$(`[data-en-${attr}]`).forEach((el) => {
        const zhAttr = `data-zh-${attr}`;
        if (!el.hasAttribute(zhAttr)) el.setAttribute(zhAttr, el.getAttribute(attr) || '');
        el.setAttribute(attr, el.getAttribute(lang === 'en' ? `data-en-${attr}` : zhAttr));
      });
    });
    $$('option[data-en]').forEach((option) => {
      if (!option.hasAttribute('data-zh')) option.setAttribute('data-zh', option.textContent);
      option.textContent = option.getAttribute(lang === 'en' ? 'data-en' : 'data-zh');
    });
    $$('[data-set-lang]').forEach((button) => {
      button.setAttribute('aria-pressed', String(button.dataset.setLang === lang));
    });
    renderRelease();
    if (remember) {
      try { localStorage.setItem('lang', lang); } catch (e) { /* 浏览器不让存就算了 */ }
      const url = new URL(location.href);
      url.searchParams.set('lang', lang);
      history.replaceState(null, '', url);
    }
  }

  // ---- 不是 Windows 时提示一下 --------------------------------------------

  function showPlatformNote() {
    const ua = navigator.userAgent || '';
    if (/Windows NT/i.test(ua)) return;
    const mobile = /Android|iPhone|iPad|iPod|Mobile|HarmonyOS/i.test(ua) ||
      (/Macintosh/.test(ua) && navigator.maxTouchPoints > 1);
    $(mobile ? '#note-mobile' : '#note-desktop').hidden = false;
  }

  function copyText(text) {
    const fallback = () => {
      const area = document.createElement('textarea');
      area.value = text;
      area.setAttribute('readonly', '');
      area.style.position = 'fixed';
      area.style.opacity = '0';
      document.body.appendChild(area);
      area.select();
      let ok = false;
      try { ok = document.execCommand('copy'); } catch (e) { ok = false; }
      area.remove();
      return ok;
    };
    if (navigator.clipboard && window.isSecureContext) {
      return navigator.clipboard.writeText(text).then(() => true, fallback);
    }
    return Promise.resolve(fallback());
  }

  function setupCopyLink() {
    const button = $('#copy-link');
    const original = button.innerHTML;
    button.addEventListener('click', () => {
      const url = new URL(location.href);
      url.hash = '';
      copyText(url.toString()).then((ok) => {
        if (!ok) return;
        button.textContent = t('copied');
        setTimeout(() => { button.innerHTML = original; }, 1600);
      });
    });
  }

  // ---- 反馈表单 → GitHub Issue -------------------------------------------

  function issueUrl(fields) {
    const make = (values) => `${REPO_URL}/issues/new?${new URLSearchParams(values)}`;
    let url = make(fields);
    if (url.length <= MAX_URL) return { url, cut: false };
    // 每次把最长的那一栏去掉一成半，直到链接够短（按字符截，不会截坏表情之类的字符）
    const chars = {};
    const keep = {};
    LONG_FIELDS.forEach((key) => {
      chars[key] = Array.from(fields[key] || '');
      keep[key] = chars[key].length;
    });
    for (let i = 0; i < 80 && url.length > MAX_URL; i += 1) {
      const longest = LONG_FIELDS.reduce((a, b) => (keep[b] > keep[a] ? b : a));
      keep[longest] = Math.floor(keep[longest] * 0.85);
      const values = Object.assign({}, fields);
      LONG_FIELDS.forEach((key) => {
        if (keep[key] < chars[key].length) values[key] = chars[key].slice(0, keep[key]).join('') + t('cut');
      });
      url = make(values);
    }
    return { url, cut: true };
  }

  function setupBugForm() {
    const form = $('#bug-form');
    const status = $('#bug-status');
    form.addEventListener('submit', (event) => {
      event.preventDefault();
      const fields = {};
      new FormData(form).forEach((value, key) => {
        const text = String(value).trim();
        if (text) fields[key] = text;
      });
      const { url, cut } = issueUrl(fields);
      status.textContent = cut ? `${t('tooLong')} ${t('opened')}` : t('opened');
      if (cut) {
        // 在这次点击里就开始复制（浏览器只在用户点击时允许写剪贴板）
        const full = [[t('whatLabel'), fields['what-happened']], [t('stepsLabel'), fields.steps]]
          .filter(([, text]) => text).map(([label, text]) => `${label}\n${text}`).join('\n\n');
        copyText(full).then((ok) => {
          if (ok) status.textContent = `${t('tooLongCopied')} ${t('opened')}`;
        });
      }
      window.open(url, '_blank', 'noopener');
    });
  }

  // ---- 开始 --------------------------------------------------------------

  setLanguage(lang, false);
  $$('[data-set-lang]').forEach((button) => {
    button.addEventListener('click', () => setLanguage(button.dataset.setLang, true));
  });
  showPlatformNote();
  setupCopyLink();
  setupBugForm();
  refreshFromGitHub();
}());
