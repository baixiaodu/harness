<template>
  <div class="home-page">
    <!-- Banner -->
    <section class="banner">
      <div class="banner__line">
        交通强国 铁路先行
      </div>
      <div class="banner__line">
        创新实干 精益卓越
      </div>
      <RouterLink
        to="/info"
        class="banner__btn"
      >
        我要报名
      </RouterLink>
    </section>

    <!-- 招聘信息 -->
    <section class="section-outer">
      <div class="section-bg section-bg--info" />
      <div class="container">
        <div class="card">
          <div class="card__head">
            <h3 class="card__title">
              <span class="tag-icon tag-icon--rect" />招聘信息
            </h3>
            <RouterLink
              to="/info"
              class="card__more"
            >
              查看更多内容 >
            </RouterLink>
          </div>
          <ul class="list">
            <li class="list__item">
              <RouterLink to="/info">
                2026年度中国铁路上海局集团有限公司机关管理岗位公开招聘公告
                <span class="new-tag">NEW</span>
              </RouterLink>
              <span class="list__date">2026-01-30</span>
            </li>
            <li class="list__item">
              <RouterLink to="/info">
                上海局集团公司2026年度高层次专业技术人才专项招聘公告
              </RouterLink>
              <span class="list__date">2026-01-25</span>
            </li>
            <li class="list__item">
              <RouterLink to="/info">
                运输部调度指挥中心调度员岗位招聘补充说明
              </RouterLink>
              <span class="list__date">2026-01-20</span>
            </li>
            <li class="list__item">
              <RouterLink to="/info">
                法律事务部法律顾问岗选拔招聘启事
              </RouterLink>
              <span class="list__date">2026-01-15</span>
            </li>
            <li class="list__item">
              <RouterLink to="/info">
                财务部综合审计管理岗内部公开招聘通知
              </RouterLink>
              <span class="list__date">2026-01-10</span>
            </li>
          </ul>
        </div>
      </div>
    </section>

    <!-- 招聘动态 -->
    <section class="section-outer">
      <div class="section-bg section-bg--news" />
      <div class="container">
        <div class="card">
          <div class="card__head">
            <h3 class="card__title">
              <span class="tag-icon tag-icon--circle" />招聘动态
            </h3>
            <RouterLink
              to="/dynamic"
              class="card__more"
            >
              进入动态频道 >
            </RouterLink>
          </div>
          <ul class="list">
            <li class="list__item">
              <RouterLink to="/dynamic">
                2026年第一批机关公开招聘笔试成绩查询入口正式开启
                <span class="new-tag">NEW</span>
              </RouterLink>
              <span class="list__date">2026-01-28</span>
            </li>
            <li class="list__item">
              <RouterLink to="/dynamic">
                关于调整机关招聘考试面试时间的紧急通知
              </RouterLink>
              <span class="list__date">2026-01-24</span>
            </li>
            <li class="list__item">
              <RouterLink to="/dynamic">
                上海局集团公司2025届入职新工岗前培训圆满结束
              </RouterLink>
              <span class="list__date">2026-01-22</span>
            </li>
            <li class="list__item">
              <RouterLink to="/dynamic">
                温馨提示：应聘者请及时在线确认面试参加意向
              </RouterLink>
              <span class="list__date">2026-01-18</span>
            </li>
            <li class="list__item">
              <RouterLink to="/dynamic">
                招聘系统维护公告：本周日凌晨将进行插件升级
              </RouterLink>
              <span class="list__date">2026-01-15</span>
            </li>
          </ul>
        </div>
      </div>
    </section>

    <!-- 相关政策 + 联系方式 -->
    <section class="section-outer">
      <div class="section-bg section-bg--policy" />
      <div class="container container--grid">
        <!-- 相关政策 -->
        <div class="card">
          <div class="card__head">
            <h3 class="card__title">
              <span class="tag-icon tag-icon--tri" />相关政策
            </h3>
            <RouterLink
              to="/policy"
              class="card__more"
            >
              查看政策汇编 >
            </RouterLink>
          </div>
          <ul class="list">
            <li class="list__item">
              <RouterLink to="/policy">
                《中国铁路上海局集团有限公司机关人员公开招聘管理实施细则》
                <span class="new-tag">NEW</span>
              </RouterLink>
              <span class="list__date">2025-12</span>
            </li>
            <li class="list__item">
              <RouterLink to="/policy">
                关于进一步规范集团公司各级机关人员选拔聘用程序的规定
              </RouterLink>
              <span class="list__date">2025-11</span>
            </li>
            <li class="list__item">
              <RouterLink to="/policy">
                江浙沪铁路人才引进落户及其随迁家属安置配套政策说明
              </RouterLink>
              <span class="list__date">2025-10</span>
            </li>
            <li class="list__item">
              <RouterLink to="/policy">
                铁路系统事业单位人事管理条例（2025年修订版摘录）
              </RouterLink>
              <span class="list__date">2025-09</span>
            </li>
            <li class="list__item">
              <RouterLink to="/policy">
                关于加强招聘工作纪律监督及防范违规行为的通知
              </RouterLink>
              <span class="list__date">2025-08</span>
            </li>
          </ul>
        </div>

        <!-- 联系方式 -->
        <div class="contact-wrap">
          <div class="contact-card">
            <h4 class="contact-card__title">
              监督举报方式
            </h4>
            <p class="contact-card__text">
              电子邮箱：recruit_jd@sh-railway.com.cn
            </p>
            <p class="contact-card__text">
              监督电话：021-XXXX1234
            </p>
            <p class="contact-card__text">
              工作时间：工作日8:00-17:00
            </p>
          </div>
          <div class="contact-card">
            <h4 class="contact-card__title">
              咨询电话
            </h4>
            <p class="contact-card__text">
              业务咨询：021-XXXX5678 (人力部)
            </p>
            <p class="contact-card__text">
              技术支持：021-XXXX9012 (信息中心)
            </p>
            <p class="contact-card__text">
              工作时间：工作日8:00-17:00
            </p>
          </div>
        </div>
      </div>
    </section>

    <!-- Footer -->
    <footer class="site-footer">
      <p>中国铁路上海局集团有限公司 版权所有 &copy; 2026</p>
      <p>机关公开招聘管理系统</p>
    </footer>
  </div>
</template>

<script setup lang="ts">
import { RouterLink } from 'vue-router'
</script>

<style scoped>
.home-page {
  width: 100%;
  background-color: var(--bg-color);
}

/* Banner */
.banner {
  height: 400px;
  background: linear-gradient(rgba(0, 0, 0, 0.3), rgba(0, 0, 0, 0.3)),
    url('/assets/photo.avif') center / cover;
  display: flex;
  flex-direction: column;
  justify-content: center;
  align-items: center;
  color: var(--bg-white);
}

.banner__line {
  font-size: 48px;
  font-weight: var(--font-weight-bold);
  margin: 5px 0;
  letter-spacing: 12px;
  text-shadow: 2px 2px 10px rgba(0, 0, 0, 0.5);
}

.banner__btn {
  margin-top: 30px;
  padding: 12px 60px;
  background: var(--railway-red);
  color: var(--bg-white);
  border: 2px solid var(--bg-white);
  font-size: 20px;
  border-radius: 40px;
  cursor: pointer;
  font-weight: var(--font-weight-bold);
  text-decoration: none;
  transition: var(--transition-normal);
}

.banner__btn:hover {
  background: var(--railway-red-hover);
}

/* Section outer with background */
.section-outer {
  width: 100%;
  padding: 80px 0;
  position: relative;
  background-color: var(--bg-color);
  overflow: hidden;
}

.section-bg {
  position: absolute;
  top: 0;
  left: 0;
  width: 100%;
  height: 100%;
  background-size: cover;
  background-position: center;
  opacity: 0.12;
  z-index: 0;
  pointer-events: none;
  -webkit-mask-image: radial-gradient(circle at var(--focal-point, center), black 10%, transparent 75%);
  mask-image: radial-gradient(circle at var(--focal-point, center), black 10%, transparent 75%);
}

.section-bg--info {
  background-image: url('/assets/background2.jpg');
  --focal-point: 85% 50%;
}

.section-bg--news {
  background-image: url('/assets/background3.jpg');
  --focal-point: 15% 50%;
}

.section-bg--policy {
  background-image: url('/assets/background4.jpg');
  --focal-point: center;
}

/* Container */
.container {
  width: 85%;
  max-width: 1150px;
  margin: 0 auto;
  position: relative;
  z-index: 1;
}

.container--grid {
  display: grid;
  grid-template-columns: 2fr 1fr;
  gap: 30px;
}

/* Card */
.card {
  background: var(--bg-white);
  border-radius: 15px;
  box-shadow: 0 10px 40px rgba(0, 0, 0, 0.06);
  border: 1px solid rgba(0, 0, 0, 0.05);
  overflow: hidden;
}

.card__head {
  padding: 22px 30px;
  border-bottom: 1px solid #f2f2f2;
  display: flex;
  justify-content: space-between;
  align-items: center;
}

.card__title {
  margin: 0;
  font-size: 20px;
  color: var(--railway-red);
  display: flex;
  align-items: center;
  font-weight: var(--font-weight-bold);
}

.card__more {
  font-size: 14px;
  color: var(--text-muted);
}

.card__more:hover {
  color: var(--railway-red);
  text-decoration: underline;
}

/* Tag icons */
.tag-icon {
  display: inline-block;
  background: var(--railway-red);
  margin-right: 12px;
}

.tag-icon--rect {
  width: 6px;
  height: 22px;
  border-radius: 2px;
}

.tag-icon--circle {
  width: 16px;
  height: 16px;
  border-radius: 50%;
}

.tag-icon--tri {
  width: 0;
  height: 0;
  border-left: 9px solid transparent;
  border-right: 9px solid transparent;
  border-bottom: 16px solid var(--railway-red);
  background: none;
}

/* List */
.list {
  list-style: none;
  padding: 10px 30px;
  margin: 0;
}

.list__item {
  padding: 18px 0;
  border-bottom: 1px dashed #eee;
  display: flex;
  justify-content: space-between;
  align-items: center;
}

.list__item:last-child {
  border: none;
}

.list__item a {
  color: var(--text-primary);
  font-size: 16px;
  font-weight: 500;
  display: flex;
  align-items: center;
}

.list__item a:hover {
  color: var(--railway-red);
}

.list__date {
  color: var(--text-muted);
  font-size: 14px;
  font-family: Arial;
}

/* NEW tag */
.new-tag {
  background: var(--railway-red);
  color: var(--bg-white);
  font-size: 10px;
  padding: 2px 7px;
  border-radius: 3px;
  margin-left: 15px;
  transform: rotate(-15deg);
  font-weight: var(--font-weight-bold);
  display: inline-block;
  box-shadow: 2px 2px 5px rgba(178, 34, 34, 0.2);
}

/* Contact cards */
.contact-wrap {
  display: flex;
  flex-direction: column;
  gap: 20px;
}

.contact-card {
  background: var(--bg-white);
  padding: 25px;
  border-radius: 15px;
  box-shadow: 0 10px 40px rgba(0, 0, 0, 0.06);
  border-left: 6px solid var(--railway-red);
}

.contact-card__title {
  margin: 0 0 12px 0;
  color: var(--railway-red);
  font-size: 17px;
  border-bottom: 1px solid #eee;
  padding-bottom: 8px;
}

.contact-card__text {
  font-size: 14px;
  color: var(--text-secondary);
  margin: 8px 0;
}

/* Footer */
.site-footer {
  background: #333;
  color: var(--bg-white);
  padding: 20px 0;
  text-align: center;
  border-top: 5px solid var(--railway-red);
}

.site-footer p {
  margin: 5px 0;
  opacity: 0.8;
}
</style>
