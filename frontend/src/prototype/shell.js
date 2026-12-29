/* 原型界面骨架（与 index.html 的 body 结构一致），由 Vue 外壳渲染后再 initConsole() */
export const consoleShell = `
  <div class="app-shell">
    <aside class="sidebar" id="sidebar">
      <div class="brand">
        <div class="brand-text">
          <strong>PurrWatch</strong>
        </div>
        <button class="sidebar-toggle" id="sidebarToggle" aria-label="收起侧栏" title="收起 / 展开侧栏">
          <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M15 6l-6 6 6 6"/></svg>
        </button>
      </div>

      <div class="nav-caption">监测与管理</div>
      <nav class="nav-list" id="navList" aria-label="主导航"></nav>

      <div class="sidebar-bottom">
        <button class="side-user" id="sideUser" type="button" aria-haspopup="true" aria-expanded="false" title="账号">
          <img class="side-avatar" id="sideAvatar" src="" alt="用户头像" />
          <span class="side-user-name" id="sideUserName">demo</span>
        </button>
        <button class="side-settings-btn" id="sideSettings" type="button" data-action="nav" data-page="settings" title="设置" aria-label="设置">
          <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="3.2"/><path d="M19.4 15a1.7 1.7 0 0 0 .3 1.9l.1.1a2 2 0 1 1-2.8 2.8l-.1-.1a1.7 1.7 0 0 0-1.9-.3 1.7 1.7 0 0 0-1 1.5V22a2 2 0 1 1-4 0v-.1a1.7 1.7 0 0 0-1.1-1.6 1.7 1.7 0 0 0-1.9.3l-.1.1a2 2 0 1 1-2.8-2.8l.1-.1a1.7 1.7 0 0 0 .3-1.9 1.7 1.7 0 0 0-1.5-1H2a2 2 0 1 1 0-4h.1a1.7 1.7 0 0 0 1.6-1.1 1.7 1.7 0 0 0-.3-1.9l-.1-.1a2 2 0 1 1 2.8-2.8l.1.1a1.7 1.7 0 0 0 1.9.3H8.3a1.7 1.7 0 0 0 1-1.5V2a2 2 0 1 1 4 0v.1a1.7 1.7 0 0 0 1 1.5 1.7 1.7 0 0 0 1.9-.3l.1-.1a2 2 0 1 1 2.8 2.8l-.1.1a1.7 1.7 0 0 0-.3 1.9v.1a1.7 1.7 0 0 0 1.5 1H22a2 2 0 1 1 0 4h-.1a1.7 1.7 0 0 0-1.5 1Z"/></svg>
        </button>
      </div>
    </aside>
    <div class="sidebar-backdrop" id="sidebarBackdrop"></div>

    <div class="main-column">
      <header class="topbar">
        <div class="topbar-left">
          <button class="icon-btn mobile-menu" id="mobileMenu" aria-label="展开菜单">
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><path d="M4 7h16M4 12h16M4 17h16"/></svg>
          </button>
          <h1 id="pageTitle">首页</h1>
        </div>
        <div class="topbar-right">
          <button class="icon-btn bell-btn" id="bellBtn" aria-label="事件告警">
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M18 8a6 6 0 0 0-12 0c0 7-3 9-3 9h18s-3-2-3-9"/><path d="M13.7 21a2 2 0 0 1-3.4 0"/></svg>
            <i class="badge" id="bellBadge">0</i>
          </button>
          <div class="user-wrap">
            <button class="avatar-btn" id="avatarBtn" title="账号" aria-haspopup="true" aria-expanded="false">
              <img src="" alt="猫咪头像" id="topAvatar" />
            </button>
            <div class="user-menu" id="userMenu" hidden>
              <div class="user-menu-head">
                <img class="user-menu-avatar" id="menuAvatar" src="" alt="" />
                <div class="user-menu-id">
                  <strong id="menuName">demo</strong>
                </div>
              </div>
              <button class="user-menu-item" id="menuAvatarPick" type="button">更换头像</button>
              <button class="user-menu-item" id="menuRename" type="button">修改显示昵称</button>
              <button class="user-menu-item" id="menuPassword" type="button">修改密码</button>
              <button class="user-menu-item is-danger" id="menuLogout" type="button">退出登录</button>
              <form class="user-menu-rename" id="menuRenameForm" hidden>
                <input id="menuRenameInput" type="text" maxlength="16" placeholder="新显示昵称" autocomplete="off" />
                <button class="user-menu-save" type="submit">保存</button>
              </form>
            </div>
          </div>
          <span class="pw-user" id="pwUser"></span>
          <input type="file" id="avatarFile" accept="image/*" hidden />
        </div>
      </header>

      <div class="pw-data-note" id="pwDataNote" hidden></div>
      <main class="page-area" id="pageArea"></main>
    </div>
  </div>

  <div class="modal-backdrop" id="modalBackdrop" hidden>
    <div class="modal" id="modal" role="dialog" aria-modal="true"></div>
  </div>
  <div class="toast-stack" id="toastStack"></div>
`
