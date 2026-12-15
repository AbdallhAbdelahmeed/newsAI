import { useEffect, useState } from "react";

// طلب JSON من الـ API، ولو فيه خطأ بيرمي رسالته
export async function api(path, options) {
  const res = await fetch(path, options);
  if (!res.ok) {
    const body = await res.json().catch(() => ({}));
    throw new Error(Array.isArray(body.detail) ? "تحقق من نطاق القيم المدخلة." : body.detail || res.statusText);
  }
  return res.json();
}

// Hook: بيجيب البيانات ويرجّع { data, error, loading }، ويعيد الجلب لما path أو deps تتغير
export function useApi(path, deps = []) {
  const [state, setState] = useState({ data: null, error: null, loading: true });
  useEffect(() => {
    let alive = true;
    setState((s) => ({ ...s, loading: true, error: null }));
    api(path)
      .then((data) => alive && setState({ data, error: null, loading: false }))
      .catch((error) => alive && setState({ data: null, error, loading: false }));
    return () => {
      alive = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [path, ...deps]);
  return state;
}
