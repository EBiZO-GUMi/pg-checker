// X（Twitter）アカウント（Firebase Auth）でログインし、チェック状態を
// Firestore の users/{uid} ドキュメントに保存する。
//
// - firebase-config.js が未設定なら何もしない（localStorage のみで動作）
// - ログイン時: クラウドとローカルのチェックを和集合でマージして両方に保存
// - ログイン中: チェック変更のたびにデバウンスして Firestore へ保存
// - ログアウト後: localStorage のみの動作に戻る（ローカルのチェックは残る）

const cfg = window.FIREBASE_CONFIG;
const area = document.getElementById('auth-area');

if (cfg && cfg.apiKey && cfg.apiKey !== 'YOUR_API_KEY' && area) {
  init().catch(err => {
    console.warn('Firebase 初期化に失敗しました。localStorage のみで動作します。', err);
    area.innerHTML = '';
  });
}

async function init() {
  const { initializeApp } = await import(
    'https://www.gstatic.com/firebasejs/10.14.1/firebase-app.js'
  );
  const {
    getAuth, TwitterAuthProvider, signInWithPopup, signInWithRedirect,
    signOut, onAuthStateChanged
  } = await import(
    'https://www.gstatic.com/firebasejs/10.14.1/firebase-auth.js'
  );
  const { getFirestore, doc, getDoc, setDoc, serverTimestamp } = await import(
    'https://www.gstatic.com/firebasejs/10.14.1/firebase-firestore.js'
  );

  const app = initializeApp(cfg);
  const auth = getAuth(app);
  const db = getFirestore(app);
  const provider = new TwitterAuthProvider();

  let currentUser = null;
  let saveTimer = null;
  let pendingIds = null;

  async function pushToCloud(state) {
    if (!currentUser) return;
    await setDoc(doc(db, 'users', currentUser.uid), {
      checked: state.checked,
      attended: state.attended,
      updatedAt: serverTimestamp()
    });
  }

  // 本体側 save() から呼ばれるフック
  window.__pgCloudSave = (state) => {
    if (!currentUser) return;
    pendingIds = state;
    clearTimeout(saveTimer);
    saveTimer = setTimeout(() => {
      pushToCloud(pendingIds).catch(err =>
        console.warn('クラウド保存に失敗しました。', err));
    }, 800);
  };

  function renderAuthUI(user) {
    area.innerHTML = '';
    if (user) {
      const label = document.createElement('span');
      label.className = 'auth-user';
      label.textContent = '☁ ' + (user.displayName || user.email || 'ログイン中');
      const btn = document.createElement('button');
      btn.className = 'auth-btn';
      btn.textContent = 'ログアウト';
      btn.onclick = () => signOut(auth);
      area.append(label, btn);
    } else {
      const btn = document.createElement('button');
      btn.className = 'auth-btn';
      btn.textContent = 'Xでログインして保存';
      btn.onclick = async () => {
        try {
          await signInWithPopup(auth, provider);
        } catch (err) {
          // ポップアップがブロックされる環境ではリダイレクト方式に切り替える
          if (err && (err.code === 'auth/popup-blocked' ||
                      err.code === 'auth/popup-closed-by-user' ||
                      err.code === 'auth/cancelled-popup-request')) {
            await signInWithRedirect(auth, provider);
          } else {
            console.warn('ログインに失敗しました。', err);
            alert('ログインに失敗しました: ' + (err && err.message ? err.message : err));
          }
        }
      };
      area.appendChild(btn);
    }
  }

  onAuthStateChanged(auth, async (user) => {
    currentUser = user;
    renderAuthUI(user);
    if (!user) return;
    try {
      const snap = await getDoc(doc(db, 'users', user.uid));
      const data = snap.exists() ? snap.data() : {};
      // 和集合でマージし、結果をクラウドにも書き戻す
      const mergedChecked = window.__pgMergeChecked(data.checked || []);
      const mergedAttended = window.__pgMergeAttended(data.attended || []);
      await pushToCloud({ checked: mergedChecked, attended: mergedAttended });
    } catch (err) {
      console.warn('クラウドのチェック取得に失敗しました。', err);
    }
  });
}
