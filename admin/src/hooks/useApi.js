/**
 * useApi — generic async data fetching hook.
 */

import { useState, useEffect, useCallback, useRef } from "react";

/**
 * @param {Function} fetcher - Async function that returns data.
 * @param {Array} deps - Dependencies array for refetching.
 * @returns {{ data, loading, error, refetch }}
 */
export function useApi(fetcher, deps = []) {
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const latest = useRef(0);

  const fetch_ = useCallback(async () => {
    const request = ++latest.current;
    setLoading(true);
    setError(null);
    try {
      const result = await fetcher();
      // A slow older request must not replace the answer to a newer one.
      if (request === latest.current) setData(result);
    } catch (err) {
      if (request === latest.current) setError(err.message || "Failed to load data");
    } finally {
      if (request === latest.current) setLoading(false);
    }
  }, deps); // intentional: deps array is spread from caller

  useEffect(() => { fetch_(); }, [fetch_]);

  return { data, loading, error, refetch: fetch_ };
}
