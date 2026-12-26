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
  TaskProgressEvent,
  UserAccount,
} from "../types/domain";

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
  const isSidebarOpen = ref<boolean>(
    typeof window !== "undefined" ? window.innerWidth >= 1024 : true
  );

  const failedTasks = ref<FailedTaskRecord[]>([]);
  const isDlqOpen = ref<boolean>(false);
  const errorMessage = ref<string | null>(null);
  const isBusy = ref<boolean>(false);

  let stopSse: (() => void) | null = null;
  let datasetPollTimer: number | null = null;

  const selectedDataset = computed<DatasetSummary | null>(
    () => datasets.value.find((d) => d.id === selectedDatasetId.value) ?? null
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
    errorMessage.value = null;
  }

  function exitDemoMode(): void {
    cleanupStreams();
    isDemoMode.value = false;
    currentUser.value = null;
    datasets.value = [];
    selectedDatasetId.value = null;
    tasks.value = [];
    currentTask.value = null;
    isEvidenceDrawerOpen.value = false;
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
    if (isDemoMode.value) {
      exitDemoMode();
      return;
    }
    await apiClient.logout().catch(() => setStoredToken(null));
    currentUser.value = null;
    datasets.value = [];
    tasks.value = [];
    currentTask.value = null;
    isEvidenceDrawerOpen.value = false;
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
      }, 2500);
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
  }

  async function selectDataset(datasetId: number): Promise<void> {
    selectedDatasetId.value = datasetId;
    if (isDemoMode.value) {
      selectTask(datasetId === 101 ? tasks.value[0] ?? null : null);
      return;
    }
    try {
      tasks.value = await apiClient.listDatasetTasks(datasetId);
      selectTask(tasks.value[0] ?? null);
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
      selectedDatasetId.value = demoDs.id;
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
      selectedDatasetId.value = demoDs.id;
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
      if (selectedDatasetId.value === datasetId) {
        selectedDatasetId.value = datasets.value[0]?.id ?? null;
      }
      return;
    }
    try {
      await apiClient.deleteDataset(datasetId);
      if (selectedDatasetId.value === datasetId) {
        selectedDatasetId.value = null;
        selectTask(null);
      }
      await refreshDatasets();
    } catch (err) {
      errorMessage.value = (err as Error).message;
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
    tasks.value = tasks.value.filter((t) => t.id !== taskId);
    if (currentTask.value?.id === taskId) {
      selectTask(tasks.value[0] ?? null);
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
      cloned.user_goal = userGoal;
      cloned.mode = mode === "AUTO" ? "ATTRIBUTION" : mode;
      tasks.value.unshift(cloned);
      currentTask.value = cloned;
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
        upsertTask(finalTask);
      },
      onError: () => {
        void apiClient.getTask(taskId).then(upsertTask).catch(() => undefined);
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
    if (!currentTask.value || currentTask.value.id === updated.id) {
      currentTask.value = updated;
      syncDefaultEvidence(updated);
    }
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

  async function submitFollowup(question: string): Promise<void> {
    if (!currentTask.value) return;
    clearError();
    isBusy.value = true;
    try {
      if (isDemoMode.value) {
        currentTask.value.followups.push({
          question,
          answer:
            "离线演示回复：根据已核验的跨表统计，POST-101 商详点击率约为 1.73%，负面主要聚焦于续航功耗簇 [S1] [M1] [C1]。",
          citation_ids: ["S1", "M1", "C1"],
          new_evidence: {},
          created_at: new Date().toISOString(),
        });
        return;
      }
      const turn = await apiClient.askFollowup(currentTask.value.id, question);
      currentTask.value.followups.push(turn);
      if (currentTask.value.report && turn.new_evidence) {
        Object.assign(currentTask.value.report.evidence_map, turn.new_evidence);
      }
    } catch (err) {
      errorMessage.value = (err as Error).message;
    } finally {
      isBusy.value = false;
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

  function cleanupStreams(): void {
    if (stopSse) {
      stopSse();
      stopSse = null;
    }
    if (datasetPollTimer !== null) {
      window.clearTimeout(datasetPollTimer);
      datasetPollTimer = null;
    }
  }

  return {
    isDemoMode,
    currentUser,
    datasets,
    selectedDatasetId,
    selectedDataset,
    tasks,
    currentTask,
    liveProgress,
    activeEvidenceId,
    evidenceFilter,
    evidenceCount,
    evidenceList,
    isEvidenceDrawerOpen,
    isImportModalOpen,
    isSidebarOpen,
    failedTasks,
    isDlqOpen,
    errorMessage,
    isBusy,
    clearError,
    openEvidenceDrawer,
    closeEvidenceDrawer,
    toggleEvidenceDrawer,
    enterDemoMode,
    exitDemoMode,
    bootstrap,
    authenticate,
    logout,
    refreshDatasets,
    selectDataset,
    selectTask,
    importBilibiliLink,
    uploadCsvBundle,
    removeDataset,
    removeTask,
    startAnalysis,
    upsertTask,
    focusEvidence,
    submitRating,
    submitFollowup,
    openDlqDrawer,
    replayDeadLetter,
  };
});
