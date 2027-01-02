// X / Google アカウント（Supabase Auth）でログインし、チェック状態を
// user_data テーブル（user_id ごとに1行）に保存する。
//
// - supabase-config.js が未設定なら何もしない（localStorage のみで動作）
// - ログイン時: クラウドとローカルのチェックを和集合でマージして両方に保存
// - ログイン中: チェック変更のたびにデバウンスして保存
// - ログアウト後: localStorage のみの動作に戻る（ローカルのチェックは残る）

const cfg = window.SUPABASE_CONFIG;
const area = document.getElementById('auth-area');

if (cfg && cfg.url && cfg.publishableKey && area) {
  init().catch(err => {
    console.warn('Supabase 初期化に失敗しました。localStorage のみで動作します。', err);
    area.innerHTML = '';
  });
}

async function init() {
  const { createClient } = await import(
    'https://cdn.jsdelivr.net/npm/@supabase/supabase-js@2/+esm'
  );
  const supabase = createClient(cfg.url, cfg.publishableKey);

  let currentUser = null;
  let saveTimer = null;
  let pendingState = null;

  async function pushToCloud(state) {
    if (!currentUser) return;
    const { error } = await supabase.from('user_data').upsert({
      user_id: currentUser.id,
      checked: state.checked,
      attended: state.attended,
      updated_at: new Date().toISOString()
    });
    if (error) throw error;
  }

  // 本体側 save() から呼ばれるフック
  window.__pgCloudSave = (state) => {
    if (!currentUser) return;
    pendingState = state;
    clearTimeout(saveTimer);
    saveTimer = setTimeout(() => {
      pushToCloud(pendingState).catch(err =>
        console.warn('クラウド保存に失敗しました。', err));
    }, 800);
  };

  async function signIn(provider) {
    const { error } = await supabase.auth.signInWithOAuth({
      provider,
      options: { redirectTo: location.origin + location.pathname }
    });
    if (error) {
      console.warn('ログインに失敗しました。', error);
      alert('ログインに失敗しました: ' + error.message);
    }
  }

  function renderAuthUI(user) {
    area.innerHTML = '';
    if (user) {
      const meta = user.user_metadata || {};
      const name = meta.user_name || meta.full_name || meta.name || user.email || 'ログイン中';
      const label = document.createElement('span');
      label.className = 'auth-user';
      label.textContent = '☁ ' + name;
      const btn = document.createElement('button');
      btn.className = 'auth-btn';
      btn.textContent = 'ログアウト';
      btn.onclick = () => supabase.auth.signOut();
      area.append(label, btn);
    } else {
      const xBtn = document.createElement('button');
      xBtn.className = 'auth-btn';
      xBtn.textContent = 'Xでログインして保存';
      xBtn.onclick = () => signIn('twitter');
      const gBtn = document.createElement('button');
      gBtn.className = 'auth-btn';
      gBtn.textContent = 'Googleでログイン';
      gBtn.onclick = () => signIn('google');
      area.append(xBtn, gBtn);
    }
  }

  supabase.auth.onAuthStateChange(async (_event, session) => {
    const user = session ? session.user : null;
    const isNewLogin = user && (!currentUser || currentUser.id !== user.id);
    currentUser = user;
    renderAuthUI(user);
    if (!user || !isNewLogin) return;
    try {
      const { data, error } = await supabase
        .from('user_data')
        .select('checked, attended')
        .eq('user_id', user.id)
        .maybeSingle();
      if (error) throw error;
      const mergedChecked = window.__pgMergeChecked((data && data.checked) || []);
      const mergedAttended = window.__pgMergeAttended((data && data.attended) || []);
      await pushToCloud({ checked: mergedChecked, attended: mergedAttended });
    } catch (err) {
      console.warn('クラウドとの同期に失敗しました。', err);
    }
  });
}
