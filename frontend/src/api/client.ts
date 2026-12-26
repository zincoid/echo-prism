import type {
  AnalysisMode,
  AnalysisTaskRecord,
  DatasetSummary,
  FailedTaskRecord,
  FollowupTurn,
  TaskProgressEvent,
  UserAccount,
} from "../types/domain";

const TOKEN_STORAGE_KEY = "echoprism_access_token";

export function getStoredToken(): string | null {
  return localStorage.getItem(TOKEN_STORAGE_KEY);
}

export function setStoredToken(token: string | null): void {
  if (token) {
    localStorage.setItem(TOKEN_STORAGE_KEY, token);
  } else {
    localStorage.removeItem(TOKEN_STORAGE_KEY);
  }
}

async function apiFetch<T>(path: string, init: RequestInit = {}): Promise<T> {
  const headers = new Headers(init.headers || {});
  const token = getStoredToken();
  if (token && !headers.has("Authorization")) {
    headers.set("Authorization", `Bearer ${token}`);
  }
  if (!(init.body instanceof FormData) && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }

  const resp = await fetch(path, {
    ...init,
    headers,
    credentials: "include",
  });

  if (resp.status === 204) {
    return undefined as T;
  }

  const data = await resp.json().catch(() => ({}));
  if (!resp.ok) {
    let msg: string = `Request failed (${resp.status})`;
    if (typeof data?.error?.message === "string") {
      msg = data.error.message;
    } else if (typeof data?.detail === "string") {
      msg = data.detail;
    } else if (Array.isArray(data?.detail)) {
      msg = data.detail
        .map((item: { msg?: string }) => item?.msg ?? JSON.stringify(item))
        .join("; ");
    }
    throw new Error(msg);
  }
  return data as T;
}

export const apiClient = {
  async getMe(): Promise<UserAccount> {
    return apiFetch<UserAccount>("/api/v1/auth/me");
  },

  async login(username: string, password: string): Promise<UserAccount> {
    const res = await apiFetch<{ user: UserAccount; access_token: string }>(
      "/api/v1/auth/login",
      {
        method: "POST",
        body: JSON.stringify({ username, password }),
      }
    );
    setStoredToken(res.access_token);
    return res.user;
  },

  async register(username: string, password: string): Promise<UserAccount> {
    const res = await apiFetch<{ user: UserAccount; access_token: string }>(
      "/api/v1/auth/register",
      {
        method: "POST",
        body: JSON.stringify({ username, password }),
      }
    );
    setStoredToken(res.access_token);
    return res.user;
  },

  async logout(): Promise<void> {
    await apiFetch<void>("/api/v1/auth/logout", { method: "POST" });
    setStoredToken(null);
  },

  async changePassword(
    currentPassword: string,
    newPassword: string
  ): Promise<UserAccount> {
    const res = await apiFetch<{ user: UserAccount; access_token: string }>(
      "/api/v1/auth/password",
      {
        method: "POST",
        body: JSON.stringify({
          current_password: currentPassword,
          new_password: newPassword,
        }),
      }
    );
    setStoredToken(res.access_token);
    return res.user;
  },

  async deleteAccount(password: string): Promise<void> {
    await apiFetch<void>("/api/v1/auth/me", {
      method: "DELETE",
      body: JSON.stringify({ password }),
    });
    setStoredToken(null);
  },

  async listDatasets(): Promise<DatasetSummary[]> {
    return apiFetch<DatasetSummary[]>("/api/v1/datasets");
  },

  async getDataset(datasetId: number): Promise<DatasetSummary> {
    return apiFetch<DatasetSummary>(`/api/v1/datasets/${datasetId}`);
  },

  async submitLinkDataset(payload: {
    source_type: string;
    source_uri: string;
    name: string;
    max_comments: number;
  }): Promise<{ dataset: DatasetSummary; reused: boolean }> {
    return apiFetch("/api/v1/datasets/link", {
      method: "POST",
      body: JSON.stringify({
        source_type: payload.source_type,
        source_uri: payload.source_uri,
        name: payload.name,
        options: { max_comments: payload.max_comments },
      }),
    });
  },

  async uploadFileDataset(payload: {
    file: File;
    name: string;
    columnMapping: Record<string, string>;
  }): Promise<{ dataset: DatasetSummary; reused: boolean }> {
    const form = new FormData();
    form.append("file", payload.file);
    form.append("source_type", "csv_package");
    form.append("name", payload.name);
    form.append("column_mapping_json", JSON.stringify(payload.columnMapping));
    return apiFetch("/api/v1/datasets/upload", {
      method: "POST",
      body: form,
    });
  },

  async cancelDataset(datasetId: number): Promise<DatasetSummary> {
    return apiFetch<DatasetSummary>(`/api/v1/datasets/${datasetId}/cancel`, {
      method: "POST",
    });
  },

  async retryDataset(datasetId: number): Promise<DatasetSummary> {
    return apiFetch<DatasetSummary>(`/api/v1/datasets/${datasetId}/retry`, {
      method: "POST",
    });
  },

  async deleteDataset(datasetId: number): Promise<void> {
    return apiFetch<void>(`/api/v1/datasets/${datasetId}`, {
      method: "DELETE",
    });
  },

  async listDatasetTasks(datasetId: number): Promise<AnalysisTaskRecord[]> {
    return apiFetch<AnalysisTaskRecord[]>(
      `/api/v1/datasets/${datasetId}/tasks`
    );
  },

  async createTask(payload: {
    dataset_id: number;
    user_goal: string;
    mode: AnalysisMode;
    force_refresh?: boolean;
  }): Promise<{ task: AnalysisTaskRecord; cached: boolean }> {
    return apiFetch("/api/v1/tasks", {
      method: "POST",
      body: JSON.stringify(payload),
    });
  },

  async getTask(taskId: string): Promise<AnalysisTaskRecord> {
    return apiFetch<AnalysisTaskRecord>(`/api/v1/tasks/${taskId}`);
  },

  async cancelTask(taskId: string): Promise<AnalysisTaskRecord> {
    return apiFetch<AnalysisTaskRecord>(`/api/v1/tasks/${taskId}/cancel`, {
      method: "POST",
    });
  },

  async retryTask(taskId: string): Promise<AnalysisTaskRecord> {
    return apiFetch<AnalysisTaskRecord>(`/api/v1/tasks/${taskId}/retry`, {
      method: "POST",
    });
  },

  async deleteTask(taskId: string): Promise<void> {
    return apiFetch<void>(`/api/v1/tasks/${taskId}`, {
      method: "DELETE",
    });
  },

  subscribeTaskEvents(
    taskId: string,
    handlers: {
      onSnapshot: (task: AnalysisTaskRecord) => void;
      onProgress: (evt: TaskProgressEvent) => void;
      onCompleted: (task: AnalysisTaskRecord) => void;
      onError: () => void;
    }
  ): () => void {
    const es = new EventSource(`/api/v1/tasks/${taskId}/events`, {
      withCredentials: true,
    });
    es.addEventListener("snapshot", (e) => {
      handlers.onSnapshot(JSON.parse((e as MessageEvent).data));
    });
    es.addEventListener("progress", (e) => {
      handlers.onProgress(JSON.parse((e as MessageEvent).data));
    });
    es.addEventListener("completed", (e) => {
      handlers.onCompleted(JSON.parse((e as MessageEvent).data));
      es.close();
    });
    es.onerror = () => {
      handlers.onError();
      es.close();
    };
    return () => es.close();
  },

  async rateTask(taskId: string, rating: -1 | 1): Promise<void> {
    return apiFetch<void>(`/api/v1/tasks/${taskId}/rating`, {
      method: "POST",
      body: JSON.stringify({ rating }),
    });
  },

  async askFollowup(taskId: string, question: string): Promise<FollowupTurn> {
    return apiFetch<FollowupTurn>(`/api/v1/tasks/${taskId}/followups`, {
      method: "POST",
      body: JSON.stringify({ question }),
    });
  },

  async listFailedTasks(): Promise<FailedTaskRecord[]> {
    return apiFetch<FailedTaskRecord[]>("/api/v1/admin/failed-tasks");
  },

  async replayFailedTask(failedId: number): Promise<FailedTaskRecord> {
    return apiFetch<FailedTaskRecord>(
      `/api/v1/admin/failed-tasks/${failedId}/replay`,
      { method: "POST" }
    );
  },

  async clearFailedTasks(): Promise<void> {
    return apiFetch<void>("/api/v1/admin/failed-tasks", {
      method: "DELETE",
    });
  },
};
