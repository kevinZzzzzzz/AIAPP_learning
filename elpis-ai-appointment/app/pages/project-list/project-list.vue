<template>
  <div class="portal-page">
    <header class="portal-hero">
      <div class="hero-badge">Powered by Elpis 2.2 Framework</div>
      <h1>Elpis 智能预约与多门店管理中台</h1>
      <p>
        基于 <strong>Model 领域模型继承 + Schema 配置驱动渲染 + 同进程 LangGraph AI Agent</strong> 构建。
        一套代码底座，同时驱动多个行业预约子系统。
      </p>
    </header>

    <main class="portal-content" v-loading="loading">
      <section
        v-for="group in modelList"
        :key="group.model?.key"
        class="model-section"
      >
        <div class="model-header">
          <div>
            <h2>{{ group.model?.name }}</h2>
            <span class="model-desc">{{ group.model?.desc || '企业级通用预约领域模型' }}</span>
          </div>
          <el-tag type="primary" effect="dark" round>
            Model Key: {{ group.model?.key }}
          </el-tag>
        </div>

        <div class="project-grid">
          <el-card
            v-for="proj in normalizeProjects(group.project)"
            :key="proj.key"
            class="project-card"
            shadow="hover"
          >
            <div class="card-top">
              <span class="proj-badge" :class="proj.key">
                {{ proj.key === 'clinic' ? '医疗门诊业态' : '高端美业业态' }}
              </span>
              <el-tag size="small" effect="plain">proj_key: {{ proj.key }}</el-tag>
            </div>
            <h3>{{ proj.name }}</h3>
            <p class="proj-desc">{{ proj.desc }}</p>
            <div class="card-features">
              <el-tag size="small" type="success">Schema 动态 CRUD</el-tag>
              <el-tag size="small" type="warning">Custom AI 工作台</el-tag>
              <el-tag v-if="proj.key === 'salon'" size="small" type="info">Sider 二级导航</el-tag>
            </div>
            <div class="card-footer">
              <el-button type="primary" class="enter-btn" @click="enterProject(proj)">
                进入 {{ proj.name }} 后台 →
              </el-button>
            </div>
          </el-card>
        </div>
      </section>
    </main>
  </div>
</template>

<script setup>
import { ref, onMounted } from 'vue';
import $curl from '$elpisCurl';

const loading = ref(false);
const modelList = ref([]);

const normalizeProjects = (projectMapOrArr) => {
  if (!projectMapOrArr) return [];
  if (Array.isArray(projectMapOrArr)) return projectMapOrArr;
  return Object.values(projectMapOrArr);
};

const fetchModelList = async () => {
  loading.value = true;
  const res = await $curl({
    method: 'get',
    url: '/api/project/model_list',
  });
  loading.value = false;
  if (res && res.success) {
    modelList.value = res.data || [];
  }
};

const enterProject = (proj) => {
  const target = proj.homePage || `/schema?proj_key=${proj.key}&key=booking`;
  window.location.href = `/view/dashboard${target}`;
};

onMounted(() => {
  fetchModelList();
});
</script>

<style scoped>
.portal-page {
  min-height: 100vh;
  background: linear-gradient(135deg, #f4f7fb 0%, #eef2ff 100%);
  padding-bottom: 60px;
}
.portal-hero {
  background: linear-gradient(120deg, #1e293b 0%, #0f172a 100%);
  color: #ffffff;
  padding: 56px 24px;
  text-align: center;
}
.hero-badge {
  display: inline-block;
  padding: 4px 14px;
  border-radius: 999px;
  background: rgba(59, 130, 246, 0.25);
  border: 1px solid rgba(96, 165, 250, 0.45);
  color: #93c5fd;
  font-size: 13px;
  margin-bottom: 14px;
}
.portal-hero h1 {
  margin: 0 0 12px;
  font-size: 32px;
  font-weight: 700;
}
.portal-hero p {
  max-width: 720px;
  margin: 0 auto;
  color: #cbd5e1;
  line-height: 1.7;
  font-size: 15px;
}
.portal-content {
  max-width: 1120px;
  margin: -28px auto 0;
  padding: 0 20px;
}
.model-section {
  background: #ffffff;
  border-radius: 16px;
  padding: 28px;
  box-shadow: 0 12px 32px rgba(15, 23, 42, 0.06);
  margin-bottom: 28px;
}
.model-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  border-bottom: 1px solid #f1f5f9;
  padding-bottom: 18px;
  margin-bottom: 24px;
}
.model-header h2 {
  margin: 0 0 4px;
  font-size: 20px;
  color: #0f172a;
}
.model-desc {
  color: #64748b;
  font-size: 13px;
}
.project-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(340px, 1fr));
  gap: 22px;
}
.project-card {
  border-radius: 12px;
  border: 1px solid #e2e8f0;
  transition: transform 0.2s ease;
}
.project-card:hover {
  transform: translateY(-3px);
}
.card-top {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-bottom: 12px;
}
.proj-badge {
  font-size: 12px;
  font-weight: 600;
  padding: 3px 10px;
  border-radius: 6px;
  background: #eff6ff;
  color: #2563eb;
}
.proj-badge.salon {
  background: #fdf2f8;
  color: #db2777;
}
.project-card h3 {
  margin: 0 0 8px;
  font-size: 19px;
  color: #1e293b;
}
.proj-desc {
  color: #475569;
  font-size: 14px;
  line-height: 1.6;
  min-height: 44px;
  margin: 0 0 14px;
}
.card-features {
  display: flex;
  gap: 8px;
  flex-wrap: wrap;
  margin-bottom: 20px;
}
.enter-btn {
  width: 100%;
  font-weight: 600;
}
</style>

