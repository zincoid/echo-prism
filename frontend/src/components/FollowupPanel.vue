<script setup lang="ts">
import { ref } from "vue";
import { Loader2, MessageSquareText, Send } from "lucide-vue-next";
import type { AnalysisTaskRecord } from "../types/domain";
import { useWorkbenchStore } from "../stores/workbench";
import { renderGroundedBlockMarkdown } from "../utils/markdown";

defineProps<{
  task: AnalysisTaskRecord;
}>();

const store = useWorkbenchStore();
const question = ref("");

async function handleAsk(): Promise<void> {
  const q = question.value.trim();
  if (q.length < 2 || store.isBusy) return;
  await store.submitFollowup(q);
  if (!store.errorMessage) {
    question.value = "";
  }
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
  <section
    v-if="task.report"
    class="rounded-2xl bg-white border border-slate-200/80 p-6 shadow-[0_1px_2px_rgba(15,23,42,0.03)] space-y-5"
    @click="onAnswerClick"
  >
    <div class="flex items-center justify-between">
      <div class="flex items-center gap-2">
        <MessageSquareText class="w-4 h-4 text-indigo-600" />
        <h3 class="text-sm font-semibold text-slate-900">继续追问</h3>
      </div>
      <span class="text-xs text-slate-400">
        支持按需下钻 SQL 指标与原话楼中楼
      </span>
    </div>

    <div
      v-if="task.followups.length > 0"
      class="space-y-4 divide-y divide-slate-100"
    >
      <div
        v-for="(turn, idx) in task.followups"
        :key="idx"
        class="pt-4 first:pt-0 space-y-2.5"
      >
        <div class="text-sm font-semibold text-slate-900">
          {{ turn.question }}
        </div>
        <div
          class="rounded-xl bg-slate-50/90 border border-slate-200/60 px-4 py-3.5 text-sm text-slate-700 leading-7 space-y-2.5 [&_ul]:list-disc [&_ul]:pl-5 [&_ul]:space-y-1 [&_ol]:list-decimal [&_ol]:pl-5 [&_ol]:space-y-1 [&_strong]:font-semibold [&_strong]:text-slate-900 [&_h3]:font-semibold [&_h3]:text-slate-900 [&_h4]:font-semibold [&_h4]:text-slate-900 [&_code]:px-1 [&_code]:py-0.5 [&_code]:rounded [&_code]:bg-slate-200/70 [&_code]:text-xs [&_code]:font-mono"
          v-html="renderGroundedBlockMarkdown(turn.answer)"
        ></div>
      </div>
    </div>

    <form
      class="flex items-center gap-2 rounded-2xl bg-slate-50 border border-slate-200/90 focus-within:bg-white focus-within:border-indigo-400 focus-within:ring-4 focus-within:ring-indigo-500/10 transition p-1.5"
      @submit.prevent="handleAsk"
    >
      <input
        v-model="question"
        type="text"
        :disabled="store.isBusy"
        placeholder="针对报告细节继续追问，例如：具体哪个固件版本改善了续航？"
        class="h-9 flex-1 bg-transparent px-3 text-sm text-slate-900 placeholder:text-slate-400 focus:outline-none disabled:opacity-60 disabled:cursor-not-allowed"
      />
      <button
        type="submit"
        :disabled="store.isBusy || question.trim().length < 2"
        class="h-9 shrink-0 px-4 rounded-xl bg-indigo-600 hover:bg-indigo-500 disabled:opacity-40 text-white text-xs font-medium inline-flex items-center justify-center gap-1.5 shadow-xs transition cursor-pointer"
      >
        <Loader2 v-if="store.isBusy" class="w-3.5 h-3.5 animate-spin" />
        <Send v-else class="w-3.5 h-3.5" />
        <span>发送</span>
      </button>
    </form>
  </section>
</template>
