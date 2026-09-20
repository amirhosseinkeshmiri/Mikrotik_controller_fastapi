"use client";

import { useEffect, useState } from "react";

import { getHealth } from "@/services/api";
import type { HealthResponse } from "@/types/health";

interface HealthState {
  data: HealthResponse | null;
  loading: boolean;
  error: boolean;
}

export function useHealth(): HealthState {
  const [state, setState] = useState<HealthState>({
    data: null,
    loading: true,
    error: false,
  });

  useEffect(() => {
    let active = true;

    getHealth()
      .then((data) => {
        if (active) setState({ data, loading: false, error: false });
      })
      .catch(() => {
        if (active) setState({ data: null, loading: false, error: true });
      });

    return () => {
      active = false;
    };
  }, []);

  return state;
}

