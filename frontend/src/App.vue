<script setup lang="ts">
import { computed, onMounted, ref } from "vue";
import {
  ArrowRight,
  Ban,
  BookOpenCheck,
  Check,
  ChevronDown,
  Layers,
  LogOut,
  PanelLeft,
  RotateCcw,
  ShieldAlert,
  Sparkles,
  Square,
  Upload,
  X,
  XCircle,
} from "lucide-vue-next";
import AccountSettingsModal from "./components/AccountSettingsModal.vue";
import AdminDlqModal from "./components/AdminDlqModal.vue";
import AuthGate from "./components/AuthGate.vue";
import DatasetIngestProgress from "./components/DatasetIngestProgress.vue";
import DatasetSidebar from "./components/DatasetSidebar.vue";
import EvidenceDrawer from "./components/EvidenceDrawer.vue";
import FollowupPanel from "./components/FollowupPanel.vue";
import ImportDatasetModal from "./components/ImportDatasetModal.vue";
import NodeProgressBar from "./components/NodeProgressBar.vue";
import ReportViewer from "./components/ReportViewer.vue";
import { useWorkbenchStore } from "./stores/workbench";
import type { AnalysisMode } from "./types/domain";

const store = useWorkbenchStore();
const goalInput = ref("");
const selectedMode = ref<AnalysisMode>("AUTO");

const MODES: { value: AnalysisMode; label: string }[] = [
  { value: "AUTO", label: "智能模式" },
  { value: "SENTIMENT", label: "舆情诊断" },
  { value: "ATTRIBUTION", label: "互动归因" },
  { value: "TOPIC_MINING", label: "话题深挖" },
  { value: "COMPARISON", label: "横向对比" },
];

const PRESET_GOALS = [
  {
    title: "高曝光低口碑反差归因",
    prompt:
      "为什么内容曝光与收藏很高，但评论区负面情绪集中？请结合统计与用户原话定位核心痛点。",
  },
  {
    title: "核心负面槽点与原话提取",
    prompt: "评论区最集中的负面槽点是什么？有哪些高赞用户原话和楼中楼回复支撑？",
  },
  {
    title: "多内容指标与口碑对比",
    prompt: "横向对比各内容作品的核心互动指标与评论区情感分布差异。",
  },
];

const userInitial = computed(() =>
  (store.currentUser?.username?.[0] ?? "U").toUpperCase()
);

const isTaskRunning = computed(
  () =>
    store.currentTask?.status === "queued" ||
    store.currentTask?.status === "running"
);

const isTaskRetryable = computed(
  () =>
    store.currentTask?.status === "failed" ||
    store.currentTask?.status === "cancelled"
);

const isDatasetIngesting = computed(
  () =>
    store.selectedDataset?.status === "pending" ||
    store.selectedDataset?.status === "processing"
);

const isDatasetRetryable = computed(
  () =>
    store.selectedDataset?.status === "cancelled" ||
    store.selectedDataset?.status === "failed"
);

const displayedGoal = computed({
  get: () => store.currentTask?.user_goal ?? goalInput.value,
  set: (val: string) => {
    if (!store.currentTask) {
      goalInput.value = val;
    }
  },
});

const displayedMode = computed({
  get: () => store.currentTask?.mode ?? selectedMode.value,
  set: (val: AnalysisMode) => {
    if (!store.currentTask) {
      selectedMode.value = val;
    }
  },
});

onMounted(() => {
  void store.bootstrap();
});

async function submitAnalysis(): Promise<void> {
  if (store.currentTask) return;
  const goal = goalInput.value.trim();
  if (
    !goal ||
    !store.selectedDataset ||
    store.selectedDataset.status !== "ready"
  ) {
    return;
  }
  await store.startAnalysis(goal, selectedMode.value);
  if (!store.errorMessage) {
    goalInput.value = "";
  }
}

async function runPreset(prompt: string): Promise<void> {
  goalInput.value = prompt;
  await submitAnalysis();
}

async function rerunCurrentTask(): Promise<void> {
  if (!store.currentTask || !store.selectedDataset) return;
  await store.retryTask(store.currentTask.id);
}
</script>

<template>
  <AuthGate v-if="!store.currentUser" />

  <div
    v-else
    class="h-screen flex flex-col bg-[#F8FAFC] text-slate-900 overflow-hidden"
  >
    <!-- Minimal Clean Topbar -->
    <header
      class="h-14 shrink-0 border-b border-slate-200/80 bg-white px-4 flex items-center justify-between gap-4 z-20"
    >
      <div class="flex items-center gap-2.5 min-w-0">
        <button
          type="button"
          aria-label="切换侧边栏"
          class="h-8 w-8 rounded-lg inline-flex items-center justify-center text-slate-500 hover:text-slate-900 hover:bg-slate-100 transition cursor-pointer shrink-0"
          :title="store.isSidebarOpen ? '收起侧边栏' : '展开侧边栏'"
          @click="store.isSidebarOpen = !store.isSidebarOpen"
        >
          <PanelLeft class="w-4 h-4" />
        </button>

        <div class="flex items-center gap-2 shrink-0">
          <div
            class="h-7 w-7 rounded-lg bg-indigo-600 text-white flex items-center justify-center shadow-xs"
          >
            <Layers class="w-4 h-4" />
          </div>
          <span class="font-semibold tracking-tight text-sm text-slate-900">
            EchoPrism
          </span>
        </div>

        <template v-if="store.selectedDataset">
          <span class="text-slate-300 select-none shrink-0">/</span>
          <button
            v-if="store.currentTask"
            type="button"
            class="text-sm text-slate-700 hover:text-slate-950 font-medium truncate max-w-[140px] sm:max-w-[200px] transition cursor-pointer"
            :title="`返回 ${store.selectedDataset.name} 概览`"
            @click="store.selectTask(null)"
          >
            {{ store.selectedDataset.name }}
          </button>
          <span
            v-else
            class="text-sm text-slate-700 font-medium truncate max-w-xs sm:max-w-md"
            :title="store.selectedDataset.name"
          >
            {{ store.selectedDataset.name }}
          </span>
        </template>

        <template v-if="store.selectedDataset && store.currentTask">
          <span class="text-slate-300 select-none shrink-0">/</span>
          <span
            class="text-sm text-slate-700 font-medium truncate max-w-[160px] sm:max-w-xs md:max-w-sm"
            :title="store.currentTask.user_goal"
          >
            {{ store.currentTask.user_goal }}
          </span>
        </template>

        <span
          v-if="store.isDemoMode"
          class="hidden md:inline-flex items-center gap-1 h-6 px-2.5 rounded-full text-[11px] font-medium bg-emerald-50 text-emerald-700 border border-emerald-200/80 shrink-0"
        >
          <Sparkles class="w-3 h-3" />
          <span>离线演示</span>
        </span>
      </div>

      <div class="flex items-center gap-2 shrink-0">
        <button
          v-if="!store.isDemoMode"
          type="button"
          class="hidden sm:inline-flex items-center gap-1.5 h-8 px-3 rounded-lg text-xs font-medium border bg-white text-slate-700 border-slate-200 hover:bg-slate-50 transition cursor-pointer"
          @click="store.enterDemoMode()"
        >
          <Sparkles class="w-3.5 h-3.5 text-indigo-500" />
          <span>进入演示</span>
        </button>

        <button
          v-else
          type="button"
          class="inline-flex items-center gap-1.5 h-8 px-3 rounded-lg text-xs font-medium border bg-emerald-50 text-emerald-700 border-emerald-200 hover:bg-emerald-100/80 transition cursor-pointer"
          @click="store.exitDemoMode()"
        >
          <Sparkles class="w-3.5 h-3.5" />
          <span>退出演示</span>
        </button>

        <button
          v-if="store.evidenceCount > 0"
          type="button"
          class="h-8 px-3 rounded-lg text-xs font-medium border inline-flex items-center gap-1.5 transition cursor-pointer"
          :class="
            store.isEvidenceDrawerOpen
              ? 'bg-indigo-50 text-indigo-700 border-indigo-200'
              : 'bg-white text-slate-700 border-slate-200 hover:bg-slate-50'
          "
          @click="store.toggleEvidenceDrawer()"
        >
          <BookOpenCheck class="w-3.5 h-3.5" />
          <span>证据溯源</span>
          <span
            class="h-4.5 min-w-4.5 px-1 rounded text-[11px] font-mono tabular-nums inline-flex items-center justify-center"
            :class="
              store.isEvidenceDrawerOpen
                ? 'bg-indigo-100 text-indigo-700'
                : 'bg-slate-100 text-slate-600'
            "
          >
            {{ store.evidenceCount }}
          </span>
        </button>

        <button
          v-if="store.currentUser.role === 'ADMIN'"
          type="button"
          class="h-8 px-3 rounded-lg text-xs font-medium border inline-flex items-center gap-1.5 transition cursor-pointer"
          :class="
            store.isDlqOpen
              ? 'bg-amber-50 text-amber-800 border-amber-200'
              : 'bg-white text-slate-700 border-slate-200 hover:bg-slate-50'
          "
          @click="store.openDlqDrawer()"
        >
          <ShieldAlert class="w-3.5 h-3.5 text-amber-500" />
          <span class="hidden sm:inline">死信台账</span>
        </button>

        <div class="h-4 w-px bg-slate-200 mx-0.5 hidden sm:block"></div>

        <div class="flex items-center gap-1.5">
          <button
            type="button"
            aria-label="账号设置"
            :disabled="store.isDemoMode"
            class="h-8 w-8 rounded-full bg-slate-100 border border-slate-200 text-slate-700 text-xs font-semibold inline-flex items-center justify-center transition"
            :class="
              store.isDemoMode
                ? 'cursor-default opacity-80'
                : 'hover:bg-slate-200/80 hover:border-slate-300 cursor-pointer'
            "
            :title="
              store.isDemoMode
                ? `${store.currentUser.username}（离线演示）`
                : `${store.currentUser.username} · 账号设置`
            "
            @click="store.isAccountModalOpen = true"
          >
            {{ userInitial }}
          </button>
          <button
            type="button"
            aria-label="退出登录"
            class="h-8 w-8 rounded-lg inline-flex items-center justify-center text-slate-400 hover:text-slate-700 hover:bg-slate-100 transition cursor-pointer"
            title="退出登录"
            @click="store.logout()"
          >
            <LogOut class="w-4 h-4" />
          </button>
        </div>
      </div>
    </header>

    <!-- Global Error Banner -->
    <div
      v-if="store.errorMessage"
      class="bg-rose-50 border-b border-rose-200 px-5 py-2.5 text-xs text-rose-700 flex items-center justify-between gap-4"
    >
      <span>{{ store.errorMessage }}</span>
      <button
        type="button"
        class="text-rose-500 hover:text-rose-700 cursor-pointer"
        @click="store.clearError()"
      >
        <X class="w-4 h-4" />
      </button>
    </div>

    <!-- Main Workspace -->
    <div class="flex-1 flex overflow-hidden relative">
      <DatasetSidebar />

      <main
        class="flex-1 overflow-y-auto transition-[padding] duration-200 ease-out"
        :class="[
          store.isSidebarOpen ? 'lg:pl-64' : '',
          store.isEvidenceDrawerOpen ? 'xl:pr-[460px]' : '',
        ]"
      >
        <div class="max-w-4xl mx-auto px-5 sm:px-8 py-6 sm:py-8 space-y-6">
          <!-- Unified Top Command Bar (Editable on New Question, Read-Only on Task View) -->
          <form
            class="rounded-2xl bg-white border border-slate-200/90 shadow-[0_1px_3px_rgba(15,23,42,0.04)] transition p-2"
            :class="
              store.currentTask
                ? 'bg-slate-50/70'
                : 'focus-within:border-indigo-400 focus-within:ring-4 focus-within:ring-indigo-500/10'
            "
            @submit.prevent="submitAnalysis"
          >
            <div class="flex flex-col sm:flex-row sm:items-center gap-2">
              <input
                v-model="displayedGoal"
                type="text"
                :readonly="Boolean(store.currentTask)"
                :disabled="!store.selectedDataset"
                placeholder="输入你想归因分析的问题，例如：为什么高曝光但评论区负面集中？"
                class="h-9 flex-1 bg-transparent px-3 text-sm placeholder:text-slate-400 focus:outline-none disabled:cursor-not-allowed"
                :class="
                  store.currentTask
                    ? 'text-slate-700 cursor-default select-text'
                    : 'text-slate-900'
                "
              />

              <div class="flex items-center justify-end gap-2 px-1 sm:px-0">
                <div class="relative shrink-0">
                  <select
                    v-model="displayedMode"
                    :disabled="Boolean(store.currentTask)"
                    class="h-9 appearance-none rounded-xl bg-slate-50 border border-slate-200/80 pl-3 pr-8 text-xs font-medium text-slate-700 transition focus:outline-none"
                    :class="
                      store.currentTask
                        ? 'opacity-75 cursor-default'
                        : 'hover:bg-slate-100 focus:border-indigo-400 cursor-pointer'
                    "
                  >
                    <option v-for="m in MODES" :key="m.value" :value="m.value">
                      {{ m.label }}
                    </option>
                  </select>
                  <ChevronDown
                    class="pointer-events-none w-3.5 h-3.5 text-slate-400 absolute right-2.5 top-1/2 -translate-y-1/2"
                  />
                </div>

                <!-- Action Button: Import Stop/Retry or Analysis Start/Stop/Retry/Done -->
                <button
                  v-if="
                    !store.currentTask &&
                    isDatasetIngesting &&
                    store.selectedDataset
                  "
                  type="button"
                  class="h-9 shrink-0 px-4 rounded-xl bg-rose-600 hover:bg-rose-500 text-white font-medium text-xs inline-flex items-center justify-center gap-1.5 shadow-xs transition cursor-pointer"
                  @click="store.cancelDataset(store.selectedDataset.id)"
                >
                  <Square class="w-3 h-3 fill-current" />
                  <span>停止导入</span>
                </button>

                <button
                  v-else-if="
                    !store.currentTask &&
                    isDatasetRetryable &&
                    store.selectedDataset
                  "
                  type="button"
                  :disabled="store.isBusy"
                  class="h-9 shrink-0 px-4 rounded-xl bg-indigo-600 hover:bg-indigo-500 disabled:opacity-40 text-white font-medium text-xs inline-flex items-center justify-center gap-1.5 shadow-xs transition cursor-pointer"
                  @click="store.retryDataset(store.selectedDataset.id)"
                >
                  <RotateCcw class="w-3.5 h-3.5" />
                  <span>重新导入</span>
                </button>

                <button
                  v-else-if="!store.currentTask"
                  type="submit"
                  :disabled="
                    !goalInput.trim() ||
                    !store.selectedDataset ||
                    store.selectedDataset.status !== 'ready' ||
                    store.isBusy
                  "
                  class="h-9 shrink-0 px-4 rounded-xl bg-indigo-600 hover:bg-indigo-500 disabled:opacity-40 text-white font-medium text-xs inline-flex items-center justify-center gap-1.5 shadow-xs transition cursor-pointer"
                >
                  <span>开始分析</span>
                  <ArrowRight class="w-3.5 h-3.5" />
                </button>

                <button
                  v-else-if="isTaskRunning"
                  type="button"
                  class="h-9 shrink-0 px-4 rounded-xl bg-rose-600 hover:bg-rose-500 text-white font-medium text-xs inline-flex items-center justify-center gap-1.5 shadow-xs transition cursor-pointer"
                  @click="store.cancelTask(store.currentTask.id)"
                >
                  <Square class="w-3 h-3 fill-current" />
                  <span>停止分析</span>
                </button>

                <button
                  v-else-if="isTaskRetryable"
                  type="button"
                  :disabled="
                    !store.selectedDataset ||
                    store.selectedDataset.status !== 'ready' ||
                    store.isBusy
                  "
                  class="h-9 shrink-0 px-4 rounded-xl bg-indigo-600 hover:bg-indigo-500 disabled:opacity-40 text-white font-medium text-xs inline-flex items-center justify-center gap-1.5 shadow-xs transition cursor-pointer"
                  @click="rerunCurrentTask"
                >
                  <RotateCcw class="w-3.5 h-3.5" />
                  <span>重新分析</span>
                </button>

                <button
                  v-else
                  type="button"
                  disabled
                  class="h-9 shrink-0 px-4 rounded-xl bg-slate-100 border border-slate-200/80 text-slate-500 font-medium text-xs inline-flex items-center justify-center gap-1.5 cursor-default"
                >
                  <Check class="w-3.5 h-3.5 text-emerald-600" />
                  <span>已完成</span>
                </button>
              </div>
            </div>
          </form>

          <!-- Active Task & Grounded Report -->
          <template v-if="store.currentTask">
            <NodeProgressBar
              :task="store.currentTask"
              :events="store.liveProgress"
            />
            <ReportViewer :task="store.currentTask" />
            <FollowupPanel :task="store.currentTask" />
          </template>

          <!-- Dataset Overview -->
          <div
            v-else-if="store.selectedDataset"
            class="space-y-6"
          >
            <!-- Dataset Snapshot Card -->
            <div
              class="rounded-2xl bg-white border border-slate-200/80 p-6 shadow-[0_1px_2px_rgba(15,23,42,0.03)]"
            >
              <div class="flex flex-wrap items-start justify-between gap-4">
                <div>
                  <div class="text-xs font-medium text-indigo-600 mb-1">
                    当前数据集概览
                  </div>
                  <h2 class="text-lg font-semibold text-slate-900">
                    {{ store.selectedDataset.name }}
                  </h2>
                </div>
                <span
                  class="h-7 px-2.5 rounded-full text-xs font-medium border inline-flex items-center shrink-0"
                  :class="
                    store.selectedDataset.status === 'ready'
                      ? 'bg-emerald-50 text-emerald-700 border-emerald-200/80'
                      : store.selectedDataset.status === 'failed'
                        ? 'bg-rose-50 text-rose-700 border-rose-200/80'
                        : store.selectedDataset.status === 'cancelled'
                          ? 'bg-slate-100 text-slate-600 border-slate-200'
                          : 'bg-amber-50 text-amber-700 border-amber-200/80'
                  "
                >
                  {{
                    store.selectedDataset.status === "ready"
                      ? "数据已就绪"
                      : store.selectedDataset.status === "failed"
                        ? "解析失败"
                        : store.selectedDataset.status === "cancelled"
                          ? "导入已停止"
                          : "正在后台处理..."
                  }}
                </span>
              </div>

              <div
                v-if="store.selectedDataset.status === 'ready'"
                class="mt-5 grid grid-cols-2 sm:grid-cols-4 gap-4"
              >
                <div class="rounded-xl bg-slate-50/80 px-4 py-3">
                  <div class="text-xs text-slate-500">内容数</div>
                  <div class="text-xl font-semibold text-slate-900 mt-1 tabular-nums">
                    {{ store.selectedDataset.stats.item_count }}
                  </div>
                </div>
                <div class="rounded-xl bg-slate-50/80 px-4 py-3">
                  <div class="text-xs text-slate-500">有效评论</div>
                  <div class="text-xl font-semibold text-slate-900 mt-1 tabular-nums">
                    {{ store.selectedDataset.stats.unique_feedback_count }}
                  </div>
                </div>
                <div class="rounded-xl bg-slate-50/80 px-4 py-3">
                  <div class="text-xs text-slate-500">话题聚类</div>
                  <div class="text-xl font-semibold text-slate-900 mt-1 tabular-nums">
                    {{ store.selectedDataset.stats.cluster_count }}
                  </div>
                </div>
                <div class="rounded-xl bg-slate-50/80 px-4 py-3">
                  <div class="text-xs text-slate-500">刷屏折叠率</div>
                  <div class="text-xl font-semibold text-slate-900 mt-1 tabular-nums">
                    {{
                      (
                        store.selectedDataset.stats.spam_fold_ratio * 100
                      ).toFixed(1)
                    }}%
                  </div>
                </div>
              </div>

              <div
                v-else-if="store.selectedDataset.status === 'cancelled'"
                class="mt-5 rounded-xl bg-slate-50 border border-slate-200/80 px-4 py-3.5 flex items-center gap-2.5 text-xs text-slate-600"
              >
                <Ban class="w-4 h-4 shrink-0 text-slate-400" />
                <span>
                  数据导入已手动停止，后台采集与语义标注已中止。点击上方「重新导入」可重新启动，或删除该条记录。
                </span>
              </div>

              <div
                v-else-if="store.selectedDataset.status === 'failed'"
                class="mt-5 rounded-xl bg-rose-50/80 border border-rose-200/80 px-4 py-3.5 flex items-start gap-2.5 text-xs text-rose-700 leading-relaxed"
              >
                <XCircle class="w-4 h-4 shrink-0 mt-0.5 text-rose-500" />
                <span class="break-words">
                  {{
                    store.selectedDataset.error_message ||
                    "数据采集或富化管道执行失败，请检查数据源配置或管理员死信台账。"
                  }}
                </span>
              </div>

              <DatasetIngestProgress
                v-else
                :dataset="store.selectedDataset"
              />

              <div
                v-if="
                  store.selectedDataset.status === 'ready' &&
                  store.selectedDataset.metric_definitions.length > 0
                "
                class="mt-4 pt-4 border-t border-slate-100 flex flex-wrap items-center gap-2 text-xs text-slate-500"
              >
                <span>已识别扩展指标：</span>
                <span
                  v-for="m in store.selectedDataset.metric_definitions"
                  :key="m.key"
                  class="px-2 py-0.5 rounded-md bg-slate-100 text-slate-700 font-medium"
                >
                  {{ m.label || m.key }}
                </span>
              </div>
            </div>

            <!-- Preset Prompt Cards -->
            <div v-if="store.selectedDataset.status === 'ready'" class="space-y-3">
              <div class="text-xs font-medium text-slate-500 px-1">
                快速开始分析
              </div>
              <div class="grid grid-cols-1 md:grid-cols-3 gap-3">
                <button
                  v-for="preset in PRESET_GOALS"
                  :key="preset.title"
                  type="button"
                  :disabled="store.isBusy"
                  class="text-left rounded-2xl bg-white border border-slate-200/80 hover:border-indigo-300 hover:shadow-sm p-4 transition cursor-pointer group"
                  @click="runPreset(preset.prompt)"
                >
                  <div
                    class="text-sm font-semibold text-slate-900 group-hover:text-indigo-700 transition mb-1.5"
                  >
                    {{ preset.title }}
                  </div>
                  <p class="text-xs text-slate-500 leading-relaxed line-clamp-3">
                    {{ preset.prompt }}
                  </p>
                </button>
              </div>
            </div>
          </div>

          <!-- No Dataset Onboarding -->
          <div
            v-else
            class="rounded-2xl bg-white border border-dashed border-slate-300/90 py-16 px-6 text-center space-y-4"
          >
            <div
              class="w-12 h-12 rounded-2xl bg-indigo-50 text-indigo-600 flex items-center justify-center mx-auto"
            >
              <Upload class="w-5 h-5" />
            </div>
            <div class="space-y-1">
              <h2 class="text-base font-semibold text-slate-900">
                导入第一份数据，开启归因分析
              </h2>
              <p class="text-sm text-slate-500 max-w-md mx-auto">
                上传 CSV/ZIP 指标与评论表，或直接粘贴 B 站公开视频链接，自动生成带交互图表与原话溯源的分析报告。
              </p>
            </div>
            <div class="flex items-center justify-center gap-3 pt-1">
              <button
                type="button"
                class="h-9 px-4 rounded-xl bg-indigo-600 hover:bg-indigo-500 text-white text-xs font-medium inline-flex items-center justify-center shadow-xs transition cursor-pointer"
                @click="store.isImportModalOpen = true"
              >
                导入数据源
              </button>
              <button
                v-if="!store.isDemoMode"
                type="button"
                class="h-9 px-4 rounded-xl bg-white border border-slate-200 hover:bg-slate-50 text-slate-700 text-xs font-medium inline-flex items-center justify-center transition cursor-pointer"
                @click="store.enterDemoMode()"
              >
                进入演示模式
              </button>
            </div>
          </div>
        </div>
      </main>

      <EvidenceDrawer />
    </div>

    <AccountSettingsModal />
    <ImportDatasetModal />
    <AdminDlqModal />
  </div>
</template>
