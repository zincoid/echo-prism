<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref } from "vue";
import {
  ChevronDown,
  ChevronRight,
  FileSpreadsheet,
  Link2,
  Loader2,
  UploadCloud,
  X,
} from "lucide-vue-next";
import { useWorkbenchStore } from "../stores/workbench";

const store = useWorkbenchStore();
const importTab = ref<"csv" | "link">("csv");

const uploadName = ref("");
const selectedFile = ref<File | null>(null);
const fileInputRef = ref<HTMLInputElement | null>(null);
const isDragging = ref(false);
const showMapping = ref(false);
const mapRawText = ref("");
const mapItemKey = ref("");
const mapLikeCount = ref("");

const linkUri = ref("");
const linkName = ref("");
const maxComments = ref(400);

function closeModal(): void {
  store.isImportModalOpen = false;
}

function handleKeydown(e: KeyboardEvent): void {
  if (e.key === "Escape" && store.isImportModalOpen) {
    closeModal();
  }
}

onMounted(() => window.addEventListener("keydown", handleKeydown));
onBeforeUnmount(() => window.removeEventListener("keydown", handleKeydown));

function pickFile(file: File | null): void {
  selectedFile.value = file;
}

function onFileChange(e: Event): void {
  const input = e.target as HTMLInputElement;
  pickFile(input.files?.[0] ?? null);
}

function onDrop(e: DragEvent): void {
  isDragging.value = false;
  const file = e.dataTransfer?.files?.[0] ?? null;
  if (file) pickFile(file);
}

function clearFile(): void {
  selectedFile.value = null;
  if (fileInputRef.value) fileInputRef.value.value = "";
}

function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
}

async function submitUpload(): Promise<void> {
  if (!selectedFile.value) return;
  const mapping: Record<string, string> = {};
  if (mapRawText.value.trim()) mapping.raw_text = mapRawText.value.trim();
  if (mapItemKey.value.trim()) mapping.item_key = mapItemKey.value.trim();
  if (mapLikeCount.value.trim()) mapping.like_count = mapLikeCount.value.trim();
  await store.uploadCsvBundle(
    selectedFile.value,
    uploadName.value.trim(),
    mapping
  );
  if (!store.errorMessage) {
    clearFile();
    uploadName.value = "";
    mapRawText.value = "";
    mapItemKey.value = "";
    mapLikeCount.value = "";
    showMapping.value = false;
  }
}

async function submitLink(): Promise<void> {
  if (!linkUri.value.trim()) return;
  await store.importBilibiliLink(
    linkUri.value.trim(),
    linkName.value.trim(),
    maxComments.value
  );
  if (!store.errorMessage) {
    linkUri.value = "";
    linkName.value = "";
  }
}
</script>

<template>
  <Teleport to="body">
    <div
      v-if="store.isImportModalOpen"
      class="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/35 backdrop-blur-[2px] p-4"
      @click.self="closeModal"
    >
      <div
        role="dialog"
        aria-modal="true"
        aria-label="导入数据源"
        class="w-full max-w-lg rounded-2xl bg-white border border-slate-200/90 shadow-2xl overflow-hidden"
      >
        <!-- Header -->
        <div
          class="px-6 py-4 border-b border-slate-100 flex items-center justify-between"
        >
          <div>
            <h2 class="text-base font-semibold text-slate-900">导入数据源</h2>
            <p class="text-xs text-slate-500 mt-0.5">
              支持通用 CSV/ZIP 数据包或 B 站公开视频评论采集
            </p>
          </div>
          <button
            type="button"
            aria-label="关闭"
            class="h-8 w-8 rounded-lg inline-flex items-center justify-center text-slate-400 hover:text-slate-700 hover:bg-slate-100 transition cursor-pointer shrink-0"
            @click="closeModal"
          >
            <X class="w-4 h-4" />
          </button>
        </div>

        <div class="p-6 space-y-5">
          <!-- Segmented Switch -->
          <div class="grid grid-cols-2 gap-1 p-1 rounded-xl bg-slate-100">
            <button
              type="button"
              class="py-2 text-xs font-medium rounded-lg flex items-center justify-center gap-1.5 transition cursor-pointer"
              :class="
                importTab === 'csv'
                  ? 'bg-white text-slate-900 shadow-xs'
                  : 'text-slate-500 hover:text-slate-700'
              "
              @click="importTab = 'csv'"
            >
              <FileSpreadsheet class="w-3.5 h-3.5" />
              上传 CSV / ZIP
            </button>
            <button
              type="button"
              class="py-2 text-xs font-medium rounded-lg flex items-center justify-center gap-1.5 transition cursor-pointer"
              :class="
                importTab === 'link'
                  ? 'bg-white text-slate-900 shadow-xs'
                  : 'text-slate-500 hover:text-slate-700'
              "
              @click="importTab = 'link'"
            >
              <Link2 class="w-3.5 h-3.5" />
              B 站公开视频
            </button>
          </div>

          <!-- CSV / ZIP Form -->
          <form
            v-if="importTab === 'csv'"
            class="space-y-4"
            @submit.prevent="submitUpload"
          >
            <div>
              <label class="block text-xs font-medium text-slate-700 mb-1.5">
                数据集名称 <span class="text-slate-400 font-normal">（选填，默认使用文件名）</span>
              </label>
              <input
                v-model="uploadName"
                type="text"
                placeholder="例如：新品首发口碑复盘数据包"
                class="h-10 w-full rounded-xl bg-white border border-slate-200 px-3.5 text-sm text-slate-900 placeholder:text-slate-400 focus:border-indigo-500 focus:ring-4 focus:ring-indigo-500/10 focus:outline-none transition"
              />
            </div>

            <!-- Drag & Drop Zone -->
            <div>
              <label class="block text-xs font-medium text-slate-700 mb-1.5">
                选择数据文件
              </label>
              <input
                ref="fileInputRef"
                type="file"
                accept=".csv,.zip"
                class="hidden"
                @change="onFileChange"
              />

              <div
                v-if="!selectedFile"
                class="rounded-xl border-2 border-dashed px-6 py-8 text-center transition cursor-pointer"
                :class="
                  isDragging
                    ? 'border-indigo-400 bg-indigo-50/60'
                    : 'border-slate-200 bg-slate-50/70 hover:border-slate-300 hover:bg-slate-50'
                "
                @click="fileInputRef?.click()"
                @dragover.prevent="isDragging = true"
                @dragleave.prevent="isDragging = false"
                @drop.prevent="onDrop"
              >
                <UploadCloud class="w-7 h-7 mx-auto text-slate-400 mb-2" />
                <div class="text-sm font-medium text-slate-700">
                  点击选择或拖拽 CSV / ZIP 文件到此处
                </div>
                <p class="text-xs text-slate-400 mt-1">
                  可单传评论表 CSV，或打包内容指标表与评论表的 ZIP
                </p>
              </div>

              <div
                v-else
                class="rounded-xl border border-indigo-200 bg-indigo-50/40 px-4 py-3 flex items-center justify-between gap-3"
              >
                <div class="flex items-center gap-3 min-w-0">
                  <div
                    class="w-9 h-9 rounded-lg bg-indigo-100 text-indigo-600 flex items-center justify-center shrink-0"
                  >
                    <FileSpreadsheet class="w-4 h-4" />
                  </div>
                  <div class="min-w-0">
                    <div class="text-sm font-medium text-slate-900 truncate">
                      {{ selectedFile.name }}
                    </div>
                    <div class="text-xs text-slate-500 tabular-nums">
                      {{ formatBytes(selectedFile.size) }}
                    </div>
                  </div>
                </div>
                <button
                  type="button"
                  class="p-1.5 rounded-lg text-slate-400 hover:text-slate-700 hover:bg-white transition cursor-pointer"
                  @click="clearFile"
                >
                  <X class="w-4 h-4" />
                </button>
              </div>
            </div>

            <!-- Advanced Column Mapping -->
            <div class="border-t border-slate-100 pt-3">
              <button
                type="button"
                class="flex items-center gap-1.5 text-xs font-medium text-slate-500 hover:text-slate-800 transition cursor-pointer"
                @click="showMapping = !showMapping"
              >
                <ChevronDown v-if="showMapping" class="w-3.5 h-3.5" />
                <ChevronRight v-else class="w-3.5 h-3.5" />
                高级选项：自定义列名映射（默认自动识别常见中英文字段）
              </button>

              <div
                v-if="showMapping"
                class="mt-3 grid grid-cols-1 sm:grid-cols-3 gap-2.5 p-3.5 rounded-xl bg-slate-50 border border-slate-200/80"
              >
                <div>
                  <label class="block text-[11px] text-slate-500 mb-1">
                    评论正文列
                  </label>
                  <input
                    v-model="mapRawText"
                    type="text"
                    placeholder="raw_text"
                    class="w-full rounded-lg bg-white border border-slate-200 px-2.5 py-1.5 text-xs text-slate-900 focus:border-indigo-500 focus:outline-none"
                  />
                </div>
                <div>
                  <label class="block text-[11px] text-slate-500 mb-1">
                    内容标识列
                  </label>
                  <input
                    v-model="mapItemKey"
                    type="text"
                    placeholder="item_key"
                    class="w-full rounded-lg bg-white border border-slate-200 px-2.5 py-1.5 text-xs text-slate-900 focus:border-indigo-500 focus:outline-none"
                  />
                </div>
                <div>
                  <label class="block text-[11px] text-slate-500 mb-1">
                    点赞数列
                  </label>
                  <input
                    v-model="mapLikeCount"
                    type="text"
                    placeholder="like_count"
                    class="w-full rounded-lg bg-white border border-slate-200 px-2.5 py-1.5 text-xs text-slate-900 focus:border-indigo-500 focus:outline-none"
                  />
                </div>
              </div>
            </div>

            <div class="flex items-center justify-end gap-2.5 pt-2">
              <button
                type="button"
                class="h-9 px-4 rounded-xl text-xs font-medium text-slate-600 hover:bg-slate-100 inline-flex items-center justify-center transition cursor-pointer"
                @click="closeModal"
              >
                取消
              </button>
              <button
                type="submit"
                :disabled="!selectedFile || store.isBusy"
                class="h-9 px-5 rounded-xl bg-indigo-600 hover:bg-indigo-500 disabled:opacity-40 text-white text-xs font-medium inline-flex items-center justify-center gap-1.5 shadow-xs transition cursor-pointer"
              >
                <Loader2 v-if="store.isBusy" class="w-3.5 h-3.5 animate-spin" />
                <span>上传并解析</span>
              </button>
            </div>
          </form>

          <!-- Bilibili Link Form -->
          <form v-else class="space-y-4" @submit.prevent="submitLink">
            <div>
              <label class="block text-xs font-medium text-slate-700 mb-1.5">
                视频链接或 BV 号
              </label>
              <input
                v-model="linkUri"
                type="text"
                required
                placeholder="粘贴 BV 号、bilibili.com 链接或 b23.tv 短链"
                class="h-10 w-full rounded-xl bg-white border border-slate-200 px-3.5 text-sm text-slate-900 placeholder:text-slate-400 focus:border-indigo-500 focus:ring-4 focus:ring-indigo-500/10 focus:outline-none transition"
              />
            </div>

            <div class="grid grid-cols-1 sm:grid-cols-3 gap-3">
              <div class="sm:col-span-2">
                <label class="block text-xs font-medium text-slate-700 mb-1.5">
                  备注名称 <span class="text-slate-400 font-normal">（选填）</span>
                </label>
                <input
                  v-model="linkName"
                  type="text"
                  placeholder="留空则自动使用视频标题"
                  class="h-10 w-full rounded-xl bg-white border border-slate-200 px-3.5 text-sm text-slate-900 placeholder:text-slate-400 focus:border-indigo-500 focus:ring-4 focus:ring-indigo-500/10 focus:outline-none transition"
                />
              </div>
              <div>
                <label class="block text-xs font-medium text-slate-700 mb-1.5">
                  评论采集上限
                </label>
                <input
                  v-model.number="maxComments"
                  type="number"
                  min="20"
                  max="2000"
                  class="h-10 w-full rounded-xl bg-white border border-slate-200 px-3.5 text-sm text-slate-900 tabular-nums focus:border-indigo-500 focus:ring-4 focus:ring-indigo-500/10 focus:outline-none transition"
                />
              </div>
            </div>

            <div class="flex items-center justify-end gap-2.5 pt-2">
              <button
                type="button"
                class="h-9 px-4 rounded-xl text-xs font-medium text-slate-600 hover:bg-slate-100 inline-flex items-center justify-center transition cursor-pointer"
                @click="closeModal"
              >
                取消
              </button>
              <button
                type="submit"
                :disabled="!linkUri.trim() || store.isBusy"
                class="h-9 px-5 rounded-xl bg-indigo-600 hover:bg-indigo-500 disabled:opacity-40 text-white text-xs font-medium inline-flex items-center justify-center gap-1.5 shadow-xs transition cursor-pointer"
              >
                <Loader2 v-if="store.isBusy" class="w-3.5 h-3.5 animate-spin" />
                <span>开始采集</span>
              </button>
            </div>
          </form>
        </div>
      </div>
    </div>
  </Teleport>
</template>
