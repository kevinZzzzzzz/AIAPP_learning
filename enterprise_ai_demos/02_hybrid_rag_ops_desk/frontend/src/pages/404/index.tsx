import React from 'react';
import { Link } from 'react-router-dom';
import styles from './index.module.scss';

const NotFound: React.FC = () => {
  return (
    <div className={styles.wrap}>
      <h1>404</h1>
      <p>抱歉，您访问的客服工作台页面不存在</p>
      <Link to="/home" className={styles.backLink}>
        返回 OpsMind 工作台
      </Link>
    </div>
  );
};

export default NotFound;
