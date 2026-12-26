import { computed, ref } from "vue";
import { defineStore } from "pinia";
import { apiClient, setStoredToken } from "../api/client";
import {
  DEMO_DATASETS,
  DEMO_FAILED_TASKS,
  DEMO_TASK,
  DEMO_USER,
} from "../mock/demoData";
import type {
  AnalysisMode,
  AnalysisTaskRecord,
  DatasetSummary,
  EvidenceItem,
  FailedTaskRecord,
  FollowupTurn,
  TaskProgressEvent,
  UserAccount,
} from "../types/domain";

export interface ActiveFollowupStream {
  taskId: string;
  question: string;
  statusStage: string;
  statusMessage: string;
  answerText: string;
}

export const useWorkbenchStore = defineStore("workbench", () => {
  const isDemoMode = ref<boolean>(
    new URLSearchParams(window.location.search).has("demo")
  );
  const currentUser = ref<UserAccount | null>(null);
  const datasets = ref<DatasetSummary[]>([]);
  const selectedDatasetId = ref<number | null>(null);
  const tasks = ref<AnalysisTaskRecord[]>([]);
  const currentTask = ref<AnalysisTaskRecord | null>(null);
  const liveProgress = ref<TaskProgressEvent[]>([]);

  const activeEvidenceId = ref<string | null>("M1");
  const evidenceFilter = ref<"ALL" | "S" | "M" | "C" | "R">("ALL");
  const isEvidenceDrawerOpen = ref<boolean>(false);
  const isImportModalOpen = ref<boolean>(false);
  const isAccountModalOpen = ref<boolean>(false);
  const isSidebarOpen = ref<boolean>(
    typeof window !== "undefined" ? window.innerWidth >= 1024 : true
  );

  const failedTasks = ref<FailedTaskRecord[]>([]);
  const isDlqOpen = ref<boolean>(false);
  const errorMessage = ref<string | null>(null);
  const isBusy = ref<boolean>(false);
  const activeFollowup = ref<ActiveFollowupStream | null>(null);

  let stopSse: (() => void) | null = null;
  let datasetPollTimer: number | null = null;
  let taskPollTimer: number | null = null;
  let followupAbortController: AbortController | null = null;

  const selectedDataset = computed<DatasetSummary | null>(
    () => datasets.value.find((d) => d.id === selectedDatasetId.value) ?? null
  );

  const selectedDatasetTasks = computed<AnalysisTaskRecord[]>(() =>
    selectedDatasetId.value === null
      ? []
      : tasks.value.filter((t) => t.dataset_id === selectedDatasetId.value)
  );

  const evidenceCount = computed<number>(
    () => Object.keys(currentTask.value?.report?.evidence_map ?? {}).length
  );

  const evidenceList = computed<EvidenceItem[]>(() => {
    const map = currentTask.value?.report?.evidence_map ?? {};
    const all = Object.values(map);
    if (evidenceFilter.value === "ALL") return all;
    return all.filter((item) =>
      item.evidence_id.startsWith(evidenceFilter.value)
    );
  });

  function clearError(): void {
    errorMessage.value = null;
  }

  function openEvidenceDrawer(): void {
    isEvidenceDrawerOpen.value = true;
    syncDefaultEvidence(currentTask.value);
  }

  function closeEvidenceDrawer(): void {
    isEvidenceDrawerOpen.value = false;
  }

  function toggleEvidenceDrawer(): void {
    if (isEvidenceDrawerOpen.value) {
      closeEvidenceDrawer();
    } else {
      openEvidenceDrawer();
    }
  }

  function enterDemoMode(): void {
    cleanupStreams();
    isDemoMode.value = true;
    currentUser.value = DEMO_USER;
    datasets.value = structuredClone(DEMO_DATASETS);
    selectedDatasetId.value = DEMO_DATASETS[0].id;
    tasks.value = [structuredClone(DEMO_TASK)];
    currentTask.value = tasks.value[0];
    failedTasks.value = structuredClone(DEMO_FAILED_TASKS);
    activeEvidenceId.value = "M1";
    isEvidenceDrawerOpen.value = false;
    isImportModalOpen.value = false;
    isAccountModalOpen.value = false;
    errorMessage.value = null;
  }

  async function exitDemoMode(): Promise<void> {
    cleanupStreams();
    isDemoMode.value = false;
    datasets.value = [];
    selectedDatasetId.value = null;
    tasks.value = [];
    currentTask.value = null;
    failedTasks.value = [];
    isDlqOpen.value = false;
    isEvidenceDrawerOpen.value = false;
    isAccountModalOpen.value = false;
    errorMessage.value = null;
    if (window.location.search.includes("demo")) {
      const url = new URL(window.location.href);
      url.searchParams.delete("demo");
      window.history.replaceState({}, "", url.toString());
    }
    await bootstrap();
  }

  async function bootstrap(): Promise<void> {
    if (isDemoMode.value) {
      enterDemoMode();
      return;
    }
    try {
      currentUser.value = await apiClient.getMe();
      await refreshDatasets();
    } catch {
      currentUser.value = null;
    }
  }

  async function authenticate(
    mode: "login" | "register",
    username: string,
    password: string
  ): Promise<void> {
    clearError();
    isBusy.value = true;
    try {
      currentUser.value =
        mode === "login"
          ? await apiClient.login(username, password)
          : await apiClient.register(username, password);
      await refreshDatasets();
    } catch (err) {
      errorMessage.value = (err as Error).message;
    } finally {
      isBusy.value = false;
    }
  }

  async function logout(): Promise<void> {
    cleanupStreams();
    isDemoMode.value = false;
    if (window.location.search.includes("demo")) {
      const url = new URL(window.location.href);
      url.searchParams.delete("demo");
      window.history.replaceState({}, "", url.toString());
    }
    await apiClient.logout().catch(() => setStoredToken(null));
    currentUser.value = null;
    datasets.value = [];
    selectedDatasetId.value = null;
    tasks.value = [];
    currentTask.value = null;
    failedTasks.value = [];
    isDlqOpen.value = false;
    isEvidenceDrawerOpen.value = false;
    isAccountModalOpen.value = false;
  }

  async function changePassword(
    currentPassword: string,
    newPassword: string
  ): Promise<void> {
    if (isDemoMode.value) return;
    currentUser.value = await apiClient.changePassword(
      currentPassword,
      newPassword
    );
  }

  async function deleteAccount(password: string): Promise<void> {
    if (isDemoMode.value) return;
    await apiClient.deleteAccount(password);
    cleanupStreams();
    currentUser.value = null;
    datasets.value = [];
    selectedDatasetId.value = null;
    tasks.value = [];
    currentTask.value = null;
    failedTasks.value = [];
    isDlqOpen.value = false;
    isEvidenceDrawerOpen.value = false;
    isImportModalOpen.value = false;
    isAccountModalOpen.value = false;
    errorMessage.value = null;
  }

  async function refreshDatasets(): Promise<void> {
    if (isDemoMode.value) return;
    datasets.value = await apiClient.listDatasets();
    if (!selectedDatasetId.value && datasets.value.length > 0) {
      await selectDataset(datasets.value[0].id);
    }
    scheduleDatasetPollingIfNeeded();
  }

  function scheduleDatasetPollingIfNeeded(): void {
    if (datasetPollTimer !== null) {
      window.clearTimeout(datasetPollTimer);
      datasetPollTimer = null;
    }
    const hasInFlight = datasets.value.some(
      (d) => d.status === "pending" || d.status === "processing"
    );
    if (hasInFlight && !isDemoMode.value) {
      datasetPollTimer = window.setTimeout(() => {
        void refreshDatasets();
      }, 1000);
    }
  }

  function scheduleTaskPollingIfNeeded(): void {
    if (taskPollTimer !== null) {
      window.clearTimeout(taskPollTimer);
      taskPollTimer = null;
    }
    const datasetId = selectedDatasetId.value;
    if (datasetId === null || isDemoMode.value) return;
    const hasUnstreamedInFlight = selectedDatasetTasks.value.some(
      (t) =>
        (t.status === "queued" || t.status === "running") &&
        !(stopSse !== null && currentTask.value?.id === t.id)
    );
    if (hasUnstreamedInFlight) {
      taskPollTimer = window.setTimeout(() => {
        void refreshCurrentDatasetTasks(datasetId);
      }, 2000);
    }
  }

  async function refreshCurrentDatasetTasks(datasetId: number): Promise<void> {
    if (isDemoMode.value || selectedDatasetId.value !== datasetId) return;
    try {
      const list = await apiClient.listDatasetTasks(datasetId);
      if (selectedDatasetId.value !== datasetId) return;
      tasks.value = list.map((fresh) => {
        if (currentTask.value && fresh.id === currentTask.value.id) {
          const isStreamingCurrent =
            stopSse !== null || activeFollowup.value?.taskId === fresh.id;
          if (!isStreamingCurrent) {
            if (
              fresh.status !== currentTask.value.status ||
              fresh.updated_at !== currentTask.value.updated_at
            ) {
              currentTask.value = fresh;
              syncDefaultEvidence(fresh);
            }
          }
          return currentTask.value;
        }
        return fresh;
      });
    } catch {
      // Keep polling silently on transient background fetch failures
    } finally {
      scheduleTaskPollingIfNeeded();
    }
  }

  function syncDefaultEvidence(task: AnalysisTaskRecord | null): void {
    const keys = Object.keys(task?.report?.evidence_map ?? {});
    if (keys.length === 0) {
      activeEvidenceId.value = null;
      return;
    }
    if (!activeEvidenceId.value || !keys.includes(activeEvidenceId.value)) {
      activeEvidenceId.value = keys[0];
    }
  }

  function selectTask(task: AnalysisTaskRecord | null): void {
    if (stopSse) {
      stopSse();
      stopSse = null;
    }
    liveProgress.value = [];
    currentTask.value = task;
    syncDefaultEvidence(task);
    if (!task?.report) {
      isEvidenceDrawerOpen.value = false;
    }
    if (
      !isDemoMode.value &&
      task &&
      (task.status === "queued" || task.status === "running")
    ) {
      attachTaskStream(task.id);
    }
    scheduleTaskPollingIfNeeded();
  }

  async function selectDataset(datasetId: number): Promise<void> {
    selectedDatasetId.value = datasetId;
    selectTask(null);
    if (isDemoMode.value) {
      return;
    }
    try {
      const list = await apiClient.listDatasetTasks(datasetId);
      if (selectedDatasetId.value === datasetId) {
        tasks.value = list;
        scheduleTaskPollingIfNeeded();
      }
    } catch (err) {
      errorMessage.value = (err as Error).message;
    }
  }

  async function importBilibiliLink(
    sourceUri: string,
    name: string,
    maxComments: number
  ): Promise<void> {
    clearError();
    if (isDemoMode.value) {
      const demoDs: DatasetSummary = {
        ...structuredClone(DEMO_DATASETS[1]),
        id: Date.now(),
        name: name || sourceUri,
        source_uri: sourceUri,
      };
      datasets.value.unshift(demoDs);
      await selectDataset(demoDs.id);
      isImportModalOpen.value = false;
      return;
    }
    isBusy.value = true;
    try {
      const { dataset } = await apiClient.submitLinkDataset({
        source_type: "bilibili",
        source_uri: sourceUri,
        name,
        max_comments: maxComments,
      });
      await refreshDatasets();
      await selectDataset(dataset.id);
      isImportModalOpen.value = false;
    } catch (err) {
      errorMessage.value = (err as Error).message;
    } finally {
      isBusy.value = false;
    }
  }

  async function uploadCsvBundle(
    file: File,
    name: string,
    columnMapping: Record<string, string>
  ): Promise<void> {
    clearError();
    if (isDemoMode.value) {
      const demoDs: DatasetSummary = {
        ...structuredClone(DEMO_DATASETS[0]),
        id: Date.now(),
        name: name || file.name,
        source_uri: file.name,
      };
      datasets.value.unshift(demoDs);
      await selectDataset(demoDs.id);
      isImportModalOpen.value = false;
      return;
    }
    isBusy.value = true;
    try {
      const { dataset } = await apiClient.uploadFileDataset({
        file,
        name,
        columnMapping,
      });
      await refreshDatasets();
      await selectDataset(dataset.id);
      isImportModalOpen.value = false;
    } catch (err) {
      errorMessage.value = (err as Error).message;
    } finally {
      isBusy.value = false;
    }
  }

  async function removeDataset(datasetId: number): Promise<void> {
    clearError();
    if (isDemoMode.value) {
      datasets.value = datasets.value.filter((d) => d.id !== datasetId);
      tasks.value = tasks.value.filter((t) => t.dataset_id !== datasetId);
      if (selectedDatasetId.value === datasetId) {
        const nextId = datasets.value[0]?.id ?? null;
        if (nextId !== null) {
          await selectDataset(nextId);
        } else {
          selectedDatasetId.value = null;
          selectTask(null);
        }
      }
      return;
    }
    try {
      await apiClient.deleteDataset(datasetId);
      if (selectedDatasetId.value === datasetId) {
        selectedDatasetId.value = null;
        tasks.value = [];
        selectTask(null);
      }
      await refreshDatasets();
    } catch (err) {
      errorMessage.value = (err as Error).message;
    }
  }

  async function cancelDataset(datasetId: number): Promise<void> {
    clearError();
    if (isDemoMode.value) {
      const hit = datasets.value.find((d) => d.id === datasetId);
      if (hit) hit.status = "cancelled";
      return;
    }
    try {
      const updated = await apiClient.cancelDataset(datasetId);
      const idx = datasets.value.findIndex((d) => d.id === datasetId);
      if (idx >= 0) datasets.value[idx] = updated;
      scheduleDatasetPollingIfNeeded();
    } catch (err) {
      errorMessage.value = (err as Error).message;
    }
  }

  async function retryDataset(datasetId: number): Promise<void> {
    clearError();
    if (isDemoMode.value) {
      const hit = datasets.value.find((d) => d.id === datasetId);
      if (hit) hit.status = "ready";
      return;
    }
    isBusy.value = true;
    try {
      const updated = await apiClient.retryDataset(datasetId);
      const idx = datasets.value.findIndex((d) => d.id === datasetId);
      if (idx >= 0) datasets.value[idx] = updated;
      scheduleDatasetPollingIfNeeded();
    } catch (err) {
      errorMessage.value = (err as Error).message;
    } finally {
      isBusy.value = false;
    }
  }

  async function removeTask(taskId: string): Promise<void> {
    clearError();
    if (!isDemoMode.value) {
      try {
        await apiClient.deleteTask(taskId);
      } catch (err) {
        errorMessage.value = (err as Error).message;
        return;
      }
    }
    if (activeFollowup.value?.taskId === taskId) {
      cancelFollowup();
    }
    tasks.value = tasks.value.filter((t) => t.id !== taskId);
    if (currentTask.value?.id === taskId) {
      selectTask(selectedDatasetTasks.value[0] ?? null);
    } else {
      scheduleTaskPollingIfNeeded();
    }
  }

  async function cancelTask(taskId: string): Promise<void> {
    clearError();
    if (isDemoMode.value) {
      const hit = tasks.value.find((t) => t.id === taskId);
      if (hit) {
        hit.status = "cancelled";
        hit.current_stage = "cancelled";
      }
      return;
    }
    try {
      if (currentTask.value?.id === taskId && stopSse) {
        stopSse();
        stopSse = null;
      }
      const updated = await apiClient.cancelTask(taskId);
      upsertTask(updated);
    } catch (err) {
      errorMessage.value = (err as Error).message;
    }
  }

  async function retryTask(taskId: string): Promise<void> {
    clearError();
    liveProgress.value = [];
    if (isDemoMode.value) {
      const idx = tasks.value.findIndex((t) => t.id === taskId);
      if (idx >= 0) {
        const existing = tasks.value[idx];
        const refreshed = structuredClone(DEMO_TASK);
        refreshed.id = existing.id;
        refreshed.dataset_id = existing.dataset_id;
        refreshed.user_goal = existing.user_goal;
        refreshed.mode = existing.mode;
        tasks.value[idx] = refreshed;
        selectTask(refreshed);
      }
      return;
    }
    isBusy.value = true;
    try {
      const updated = await apiClient.retryTask(taskId);
      upsertTask(updated);
      if (updated.status === "queued" || updated.status === "running") {
        attachTaskStream(updated.id);
      }
      scheduleTaskPollingIfNeeded();
    } catch (err) {
      errorMessage.value = (err as Error).message;
    } finally {
      isBusy.value = false;
    }
  }

  async function startAnalysis(
    userGoal: string,
    mode: AnalysisMode
  ): Promise<void> {
    if (!selectedDatasetId.value) return;
    clearError();
    liveProgress.value = [];

    if (isDemoMode.value) {
      const cloned = structuredClone(DEMO_TASK);
      cloned.id = `demo-${Date.now()}`;
      cloned.dataset_id = selectedDatasetId.value;
      cloned.user_goal = userGoal;
      cloned.mode = mode === "AUTO" ? "ATTRIBUTION" : mode;
      tasks.value.unshift(cloned);
      selectTask(cloned);
      return;
    }

    isBusy.value = true;
    try {
      const { task, cached } = await apiClient.createTask({
        dataset_id: selectedDatasetId.value,
        user_goal: userGoal,
        mode,
      });
      const existingIdx = tasks.value.findIndex((t) => t.id === task.id);
      if (existingIdx >= 0) {
        tasks.value[existingIdx] = task;
      } else {
        tasks.value.unshift(task);
      }
      currentTask.value = task;
      syncDefaultEvidence(task);
      if (!cached && (task.status === "queued" || task.status === "running")) {
        attachTaskStream(task.id);
      }
      scheduleTaskPollingIfNeeded();
    } catch (err) {
      errorMessage.value = (err as Error).message;
    } finally {
      isBusy.value = false;
    }
  }

  function attachTaskStream(taskId: string): void {
    if (stopSse) stopSse();
    stopSse = apiClient.subscribeTaskEvents(taskId, {
      onSnapshot: (snapshot) => {
        upsertTask(snapshot);
      },
      onProgress: (evt) => {
        liveProgress.value.push(evt);
        const target =
          currentTask.value && currentTask.value.id === evt.task_id
            ? currentTask.value
            : tasks.value.find((t) => t.id === evt.task_id) ?? null;
        if (target) {
          target.status = evt.status;
          target.current_stage = evt.stage;
          const d = evt.detail;
          if (d) {
            if (typeof d.tool_steps === "number") {
              target.telemetry.tool_steps = Math.max(
                target.telemetry.tool_steps,
                d.tool_steps
              );
            }
            if (typeof d.critic_round === "number") {
              target.telemetry.critic_rounds = Math.max(
                target.telemetry.critic_rounds,
                d.critic_round
              );
            }
            if (typeof d.evidence_count === "number") {
              target.telemetry.evidence_count = Math.max(
                target.telemetry.evidence_count ?? 0,
                d.evidence_count
              );
            }
            if (d.node_durations_ms) {
              target.telemetry.node_durations_ms = {
                ...target.telemetry.node_durations_ms,
                ...d.node_durations_ms,
              };
            }
          }
        }
      },
      onCompleted: (finalTask) => {
        stopSse = null;
        upsertTask(finalTask);
      },
      onError: () => {
        stopSse = null;
        void apiClient
          .getTask(taskId)
          .then(upsertTask)
          .catch(() => scheduleTaskPollingIfNeeded());
      },
    });
  }

  function upsertTask(updated: AnalysisTaskRecord): void {
    const idx = tasks.value.findIndex((t) => t.id === updated.id);
    if (idx >= 0) {
      tasks.value[idx] = updated;
    } else {
      tasks.value.unshift(updated);
    }
    if (currentTask.value?.id === updated.id) {
      currentTask.value = updated;
      syncDefaultEvidence(updated);
    }
    scheduleTaskPollingIfNeeded();
  }

  function focusEvidence(evidenceId: string): void {
    const clean = evidenceId.replace(/[\[\]\s]/g, "");
    if (!clean) return;
    evidenceFilter.value = "ALL";
    activeEvidenceId.value = clean;
    isEvidenceDrawerOpen.value = true;
    window.setTimeout(() => {
      const el = document.getElementById(`evidence-card-${clean}`);
      el?.scrollIntoView({ behavior: "smooth", block: "nearest" });
    }, 80);
  }

  async function submitRating(rating: -1 | 1): Promise<void> {
    if (!currentTask.value) return;
    if (isDemoMode.value) {
      currentTask.value.user_rating = rating;
      return;
    }
    try {
      await apiClient.rateTask(currentTask.value.id, rating);
      currentTask.value.user_rating = rating;
    } catch (err) {
      errorMessage.value = (err as Error).message;
    }
  }

  function applyFollowupTurn(targetTaskId: string, turn: FollowupTurn): void {
    const targets = new Set<AnalysisTaskRecord>();
    const inList = tasks.value.find((t) => t.id === targetTaskId);
    if (inList) targets.add(inList);
    if (currentTask.value?.id === targetTaskId) targets.add(currentTask.value);
    for (const target of targets) {
      target.followups.push(turn);
      if (target.report && turn.new_evidence) {
        Object.assign(target.report.evidence_map, turn.new_evidence);
      }
    }
  }

  function cancelFollowup(): void {
    followupAbortController?.abort();
    followupAbortController = null;
    activeFollowup.value = null;
  }

  async function submitFollowup(question: string): Promise<boolean> {
    const targetTaskId = currentTask.value?.id;
    if (!targetTaskId || activeFollowup.value) return false;
    clearError();

    const controller = new AbortController();
    followupAbortController = controller;
    activeFollowup.value = {
      taskId: targetTaskId,
      question,
      statusStage: "thinking",
      statusMessage: "正在结合报告与证据分析问题...",
      answerText: "",
    };

    try {
      if (isDemoMode.value) {
        const demoText =
          "离线演示回复：根据已核验的跨表统计，POST-101 商详点击率约为 1.73%，负面主要聚焦于续航功耗簇 [S1] [M1] [C1]。";
        for (let i = 0; i < demoText.length; i += 8) {
          if (controller.signal.aborted) return false;
          if (activeFollowup.value?.taskId === targetTaskId) {
            activeFollowup.value.statusStage = "streaming";
            activeFollowup.value.statusMessage = "正在生成回答...";
            activeFollowup.value.answerText += demoText.slice(i, i + 8);
          }
          await new Promise((r) => window.setTimeout(r, 20));
        }
        if (controller.signal.aborted) return false;
        applyFollowupTurn(targetTaskId, {
          question,
          answer: demoText,
          citation_ids: ["S1", "M1", "C1"],
          new_evidence: {},
          created_at: new Date().toISOString(),
        });
        return true;
      }

      await apiClient.streamFollowup(
        targetTaskId,
        question,
        {
          onStatus: (evt) => {
            if (activeFollowup.value?.taskId === targetTaskId) {
              activeFollowup.value.statusStage = evt.stage;
              activeFollowup.value.statusMessage = evt.message;
            }
          },
          onToken: (delta) => {
            if (activeFollowup.value?.taskId === targetTaskId) {
              activeFollowup.value.statusStage = "streaming";
              activeFollowup.value.statusMessage = "正在生成回答...";
              activeFollowup.value.answerText += delta;
            }
          },
          onReset: () => {
            if (activeFollowup.value?.taskId === targetTaskId) {
              activeFollowup.value.answerText = "";
            }
          },
          onDone: (turn) => {
            applyFollowupTurn(targetTaskId, turn);
          },
        },
        controller.signal
      );
      return true;
    } catch (err) {
      if (
        controller.signal.aborted ||
        (err instanceof DOMException && err.name === "AbortError")
      ) {
        return false;
      }
      errorMessage.value = (err as Error).message;
      return false;
    } finally {
      if (followupAbortController === controller) {
        followupAbortController = null;
        activeFollowup.value = null;
      }
    }
  }

  async function openDlqDrawer(): Promise<void> {
    isDlqOpen.value = true;
    if (isDemoMode.value) return;
    try {
      failedTasks.value = await apiClient.listFailedTasks();
    } catch (err) {
      errorMessage.value = (err as Error).message;
    }
  }

  async function replayDeadLetter(failedId: number): Promise<void> {
    clearError();
    if (isDemoMode.value) {
      const hit = failedTasks.value.find((f) => f.id === failedId);
      if (hit) hit.status = "replayed";
      return;
    }
    try {
      const updated = await apiClient.replayFailedTask(failedId);
      const idx = failedTasks.value.findIndex((f) => f.id === failedId);
      if (idx >= 0) failedTasks.value[idx] = updated;
      await refreshDatasets();
    } catch (err) {
      errorMessage.value = (err as Error).message;
    }
  }

  async function clearDeadLetters(): Promise<void> {
    clearError();
    if (isDemoMode.value) {
      failedTasks.value = [];
      return;
    }
    isBusy.value = true;
    try {
      await apiClient.clearFailedTasks();
      failedTasks.value = [];
    } catch (err) {
      errorMessage.value = (err as Error).message;
    } finally {
      isBusy.value = false;
    }
  }

  function cleanupStreams(): void {
    if (stopSse) {
      stopSse();
      stopSse = null;
    }
    if (datasetPollTimer !== null) {
      window.clearTimeout(datasetPollTimer);
      datasetPollTimer = null;
    }
    if (taskPollTimer !== null) {
      window.clearTimeout(taskPollTimer);
      taskPollTimer = null;
    }
  }

  return {
    isDemoMode,
    currentUser,
    datasets,
    selectedDatasetId,
    selectedDataset,
    selectedDatasetTasks,
    tasks,
    currentTask,
    liveProgress,
    activeEvidenceId,
    evidenceFilter,
    evidenceCount,
    evidenceList,
    isEvidenceDrawerOpen,
    isImportModalOpen,
    isAccountModalOpen,
    isSidebarOpen,
    failedTasks,
    isDlqOpen,
    errorMessage,
    isBusy,
    activeFollowup,
    clearError,
    openEvidenceDrawer,
    closeEvidenceDrawer,
    toggleEvidenceDrawer,
    enterDemoMode,
    exitDemoMode,
    bootstrap,
    authenticate,
    logout,
    changePassword,
    deleteAccount,
    refreshDatasets,
    selectDataset,
    selectTask,
    importBilibiliLink,
    uploadCsvBundle,
    cancelDataset,
    retryDataset,
    removeDataset,
    removeTask,
    cancelTask,
    retryTask,
    startAnalysis,
    upsertTask,
    focusEvidence,
    submitRating,
    submitFollowup,
    cancelFollowup,
    openDlqDrawer,
    replayDeadLetter,
    clearDeadLetters,
  };
});
