import React from 'react';
import { Link } from 'react-router-dom';
import styles from './index.module.scss';

const NotFound: React.FC = () => {
  return (
    <div className={styles.wrap}>
      <h1>404</h1>
      <p>抱歉，您访问的看板页面不存在</p>
      <Link to="/home" className={styles.backLink}>
        返回 DataPulse BI 首页
      </Link>
    </div>
  );
};

export default NotFound;
