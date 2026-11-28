import { useEffect, useState } from "react";

/** Follows `value` after it has stayed the same for `ms`. Used for search-as-you-type. */
export function useDebounced<T>(value: T, ms = 250): T {
  const [v, setV] = useState(value);
  useEffect(() => {
    const t = setTimeout(() => setV(value), ms);
    return () => clearTimeout(t);
  }, [value, ms]);
  return v;
}
