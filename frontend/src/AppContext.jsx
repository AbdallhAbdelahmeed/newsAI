import { createContext, useContext } from "react";

// حاجات مشتركة بين الصفحات: التنبيهات، مفتاح تحديث البيانات، المحفوظات، والثيم
export const AppContext = createContext({
  refreshKey: 0, bump: () => {}, showToast: () => {},
  saved: [], toggleSaved: () => {}, theme: "light", toggleTheme: () => {},
});
export const useApp = () => useContext(AppContext);