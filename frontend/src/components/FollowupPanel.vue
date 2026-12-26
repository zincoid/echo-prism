<script setup lang="ts">
import { ref } from "vue";
import { MessageSquarePlus, Send } from "lucide-vue-next";
import type { AnalysisTaskRecord } from "../types/domain";
import { useWorkbenchStore } from "../stores/workbench";
import { renderGroundedMarkdown } from "../utils/markdown";

defineProps<{
  task: AnalysisTaskRecord;
}>();

const store = useWorkbenchStore();
const question = ref("");

async function handleAsk(): Promise<void> {
  const q = question.value.trim();
  if (q.length < 2) return;
  question.value = "";
  await store.submitFollowup(q);
}

function onAnswerClick(event: MouseEvent): void {
  const target = (event.target as HTMLElement | null)?.closest(
    "[data-evidence-id]"
  ) as HTMLElement | null;
  const eid = target?.getAttribute("data-evidence-id");
  if (eid) {
    store.focusEvidence(eid);
  }
}
</script>

<template>
  <div
    v-if="task.report"
    class="rounded-2xl border border-slate-800 bg-slate-900/70 p-4 space-y-3"
    @click="onAnswerClick"
  >
    <div class="flex items-center gap-2 text-xs font-semibold text-slate-300">
      <MessageSquarePlus class="w-4 h-4 text-sky-400" />
      基于只读沙箱与证据目录的多轮有据追问
    </div>

    <div v-if="task.followups.length > 0" class="space-y-2.5">
      <div
        v-for="(turn, idx) in task.followups"
        :key="idx"
        class="rounded-xl bg-slate-950/80 border border-slate-800 p-3 space-y-1.5"
      >
        <div class="text-xs font-medium text-sky-300">Q: {{ turn.question }}</div>
        <div
          class="text-xs text-slate-200 leading-relaxed"
          v-html="renderGroundedMarkdown(turn.answer)"
        ></div>
      </div>
    </div>

    <form class="flex gap-2" @submit.prevent="handleAsk">
      <input
        v-model="question"
        type="text"
        placeholder="继续追问细节（自动按需调用 SQL 沙箱或检索楼中楼原话，例如：具体哪个固件版本好转？）"
        class="flex-1 rounded-lg bg-slate-950 border border-slate-800 px-3 py-2 text-xs text-white focus:border-sky-500 focus:outline-none"
      />
      <button
        type="submit"
        :disabled="store.isBusy || question.trim().length < 2"
        class="shrink-0 px-3.5 py-2 rounded-lg bg-sky-500 hover:bg-sky-400 disabled:opacity-40 text-slate-950 text-xs font-semibold flex items-center gap-1.5 transition cursor-pointer"
      >
        <Send class="w-3.5 h-3.5" />
        追问
      </button>
    </form>
  </div>
</template>
