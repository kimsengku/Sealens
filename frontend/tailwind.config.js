/** 목업 1·2 다크 관제 테마 색상 */
export default {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        bg: "#0a1222",
        panel: "#0f1a2e",
        panel2: "#13213a",
        line: "#1f2e4a",
        ink: "#e6edf7",
        muted: "#8a9bb8",
        dark: "#ff5a5f",      // 신호 소실
        meet: "#ffa940",      // 접선·배회
        dev: "#ffd23f",       // 항로 이탈
        info: "#4f8cff",      // 정보 불일치 / 강조
        ok: "#3ddc84",
        route: "#1f4fa0",
      },
      fontFamily: { sans: ["Pretendard", "Noto Sans KR", "system-ui", "sans-serif"] },
    },
  },
  plugins: [],
};
