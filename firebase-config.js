// Firebase 設定。
// Firebase コンソール (https://console.firebase.google.com/) でプロジェクトを作成し、
// 「プロジェクトの設定 > マイアプリ > ウェブアプリ」で表示される firebaseConfig を
// 下のプレースホルダと置き換えてください。手順の詳細は README.md を参照。
//
// 未設定（プレースホルダのまま）の場合、ログイン機能は無効になり、
// チェック状態は従来通り localStorage にのみ保存されます。
// なお apiKey は公開されても問題ない識別子です（アクセス制御は
// Firestore セキュリティルールと承認済みドメインで行います）。
window.FIREBASE_CONFIG = {
  apiKey: "YOUR_API_KEY",
  authDomain: "YOUR_PROJECT.firebaseapp.com",
  projectId: "YOUR_PROJECT",
  storageBucket: "YOUR_PROJECT.appspot.com",
  messagingSenderId: "YOUR_SENDER_ID",
  appId: "YOUR_APP_ID"
};
