<script setup lang="ts">
import { onMounted, ref } from "vue";
import {
  Layers,
  LogOut,
  Play,
  ShieldAlert,
  Sparkles,
  X,
} from "lucide-vue-next";
import AdminDlqModal from "./components/AdminDlqModal.vue";
import AuthGate from "./components/AuthGate.vue";
import DatasetSidebar from "./components/DatasetSidebar.vue";
import EvidenceDrawer from "./components/EvidenceDrawer.vue";
import FollowupPanel from "./components/FollowupPanel.vue";
import NodeProgressBar from "./components/NodeProgressBar.vue";
import ReportViewer from "./components/ReportViewer.vue";
import { useWorkbenchStore } from "./stores/workbench";
import type { AnalysisMode } from "./types/domain";

const store = useWorkbenchStore();
const goalInput = ref(
  "为什么内容曝光与收藏很高，但评论区负面情绪集中？请结合统计与用户原话定位核心痛点。"
);
const selectedMode = ref<AnalysisMode>("AUTO");

const MODES: { value: AnalysisMode; label: string }[] = [
  { value: "AUTO", label: "AUTO 自动路由" },
  { value: "SENTIMENT", label: "舆情口碑诊断" },
  { value: "ATTRIBUTION", label: "传播互动归因" },
  { value: "TOPIC_MINING", label: "痛点需求挖掘" },
  { value: "COMPARISON", label: "多内容横向对比" },
];

const PRESET_GOALS = [
  "核心负面槽点是什么？有哪些高赞用户原话支撑？",
  "曝光量、互动指标与评论区真实口碑是否存在反差？",
  "横向对比各内容作品的转化指标与评论情绪差异",
];

onMounted(() => {
  void store.bootstrap();
});

async function submitAnalysis(): Promise<void> {
  if (!goalInput.value.trim() || !store.selectedDataset) return;
  await store.startAnalysis(goalInput.value.trim(), selectedMode.value);
}
</script>

<template>
  <AuthGate v-if="!store.currentUser" />

  <div v-else class="h-screen flex flex-col bg-slate-950 text-slate-100 overflow-hidden">
    <!-- Top Header -->
    <header
      class="h-13 shrink-0 border-b border-slate-800 bg-slate-900/90 px-4 flex items-center justify-between"
    >
      <div class="flex items-center gap-2.5">
        <div
          class="h-8 w-8 rounded-lg bg-sky-500/20 border border-sky-400/30 flex items-center justify-center text-sky-400"
        >
          <Layers class="w-4 h-4" />
        </div>
        <span class="font-bold tracking-tight text-sm text-white">EchoPrism</span>
        <span class="text-xs text-slate-500 hidden sm:inline">
          多源内容数据与互动评论归因工作台
        </span>
        <span
          v-if="store.isDemoMode"
          class="ml-2 px-2 py-0.5 rounded-full text-[11px] font-medium bg-emerald-500/15 text-emerald-300 border border-emerald-500/30 flex items-center gap-1"
        >
          <Sparkles class="w-3 h-3" />
          离线演示模式 (?demo)
        </span>
      </div>

      <div class="flex items-center gap-2.5">
        <button
          v-if="!store.isDemoMode"
          type="button"
          class="px-2.5 py-1 rounded-lg border border-emerald-500/30 bg-emerald-500/10 text-emerald-300 text-xs hover:bg-emerald-500/20 transition cursor-pointer"
          @click="store.enterDemoMode()"
        >
          加载演示样本
        </button>

        <button
          v-if="store.currentUser.role === 'ADMIN'"
          type="button"
          class="px-2.5 py-1 rounded-lg border border-slate-800 bg-slate-950 hover:border-amber-500/40 text-xs text-slate-300 flex items-center gap-1.5 transition cursor-pointer"
          @click="store.openDlqDrawer()"
        >
          <ShieldAlert class="w-3.5 h-3.5 text-amber-400" />
          死信台账
        </button>

        <span class="text-xs text-slate-400 font-mono">
          {{ store.currentUser.username }}
        </span>
        <button
          type="button"
          class="p-1.5 rounded-lg text-slate-400 hover:text-white hover:bg-slate-800 transition cursor-pointer"
          title="退出"
          @click="store.logout()"
        >
          <LogOut class="w-4 h-4" />
        </button>
      </div>
    </header>

    <!-- Global Error Banner -->
    <div
      v-if="store.errorMessage"
      class="bg-rose-500/15 border-b border-rose-500/30 px-4 py-2 text-xs text-rose-200 flex items-center justify-between"
    >
      <span>{{ store.errorMessage }}</span>
      <button type="button" class="cursor-pointer" @click="store.clearError()">
        <X class="w-3.5 h-3.5" />
      </button>
    </div>

    <!-- 3-Pane Analytical Workbench -->
    <div class="flex-1 flex overflow-hidden">
      <DatasetSidebar />

      <!-- Center Attribution Workspace -->
      <main class="flex-1 overflow-y-auto p-5 space-y-4">
        <!-- Analysis Goal Composer -->
        <div class="rounded-2xl border border-slate-800 bg-slate-900/70 p-4 space-y-3">
          <div class="flex flex-wrap items-center justify-between gap-2">
            <div class="text-xs text-slate-300">
              当前数据集：
              <strong class="text-white">
                {{ store.selectedDataset?.name ?? "未选择数据集" }}
              </strong>
            </div>

            <select
              v-model="selectedMode"
              class="rounded-lg bg-slate-950 border border-slate-800 px-2.5 py-1 text-xs text-slate-200 focus:border-sky-500 focus:outline-none"
            >
              <option v-for="m in MODES" :key="m.value" :value="m.value">
                {{ m.label }}
              </option>
            </select>
          </div>

          <form class="flex gap-2.5" @submit.prevent="submitAnalysis">
            <input
              v-model="goalInput"
              type="text"
              placeholder="输入分析目标，LangGraph 将自动规划假设、执行只读 SQL 与混合检索并硬校验回填..."
              class="flex-1 rounded-xl bg-slate-950 border border-slate-800 px-3.5 py-2.5 text-sm text-white focus:border-sky-500 focus:outline-none"
            />
            <button
              type="submit"
              :disabled="
                !store.selectedDataset ||
                store.selectedDataset.status !== 'ready' ||
                store.isBusy
              "
              class="shrink-0 px-4 py-2.5 rounded-xl bg-sky-500 hover:bg-sky-400 disabled:opacity-40 text-slate-950 font-semibold text-xs flex items-center gap-1.5 transition cursor-pointer"
            >
              <Play class="w-3.5 h-3.5" />
              启动归因分析
            </button>
          </form>

          <div class="flex flex-wrap items-center gap-1.5">
            <button
              v-for="preset in PRESET_GOALS"
              :key="preset"
              type="button"
              class="px-2.5 py-1 rounded-full bg-slate-950 border border-slate-800 hover:border-sky-500/40 text-[11px] text-slate-400 hover:text-slate-200 transition cursor-pointer"
              @click="goalInput = preset"
            >
              {{ preset }}
            </button>
          </div>

          <!-- Historical Task Switcher -->
          <div
            v-if="store.tasks.length > 1"
            class="pt-2 border-t border-slate-800/80 flex items-center gap-1.5 overflow-x-auto"
          >
            <span class="text-[11px] text-slate-500 shrink-0">历史分析:</span>
            <button
              v-for="t in store.tasks"
              :key="t.id"
              type="button"
              class="px-2.5 py-1 rounded-lg text-[11px] border truncate max-w-56 transition cursor-pointer"
              :class="
                store.currentTask?.id === t.id
                  ? 'border-sky-500/50 bg-sky-500/15 text-sky-200'
                  : 'border-slate-800 bg-slate-950 text-slate-400'
              "
              @click="store.currentTask = t"
            >
              {{ t.user_goal }}
            </button>
          </div>
        </div>

        <template v-if="store.currentTask">
          <NodeProgressBar
            :task="store.currentTask"
            :events="store.liveProgress"
          />
          <ReportViewer :task="store.currentTask" />
          <FollowupPanel :task="store.currentTask" />
        </template>

        <div
          v-else
          class="rounded-2xl border border-dashed border-slate-800 py-20 text-center text-xs text-slate-500"
        >
          选择左侧就绪的数据集并输入分析问题，即可生成句句可回溯的归因报告与交互图表。
        </div>
      </main>

      <EvidenceDrawer />
    </div>

    <AdminDlqModal />
  </div>
</template>
