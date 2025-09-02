#!/usr/bin/env python3

"""
Memory monitoring script for the NSFW bot project
Ensures we stay within 2GB memory limit
"""

import os
import sys
import psutil
import time
import subprocess
from pathlib import Path

# Add parent directory to path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from database.redis_manager import RedisManager

class MemoryMonitor:
    def __init__(self):
        self.project_name = "nsfw-bot"
        self.max_memory_gb = 2.0
        self.warning_threshold = 1.5  # Warn at 1.5GB
        self.critical_threshold = 1.8  # Critical at 1.8GB
        
    def get_process_memory(self, name_pattern):
        """Get memory usage for processes matching pattern"""
        total_memory = 0
        processes = []
        
        for proc in psutil.process_iter(['pid', 'name', 'cmdline', 'memory_info']):
            try:
                cmdline = ' '.join(proc.info['cmdline'] or [])
                if self.project_name in cmdline or name_pattern in cmdline:
                    mem_mb = proc.info['memory_info'].rss / 1024 / 1024
                    total_memory += mem_mb
                    processes.append({
                        'pid': proc.info['pid'],
                        'name': proc.info['name'],
                        'memory_mb': mem_mb
                    })
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                pass
        
        return total_memory, processes
    
    def get_redis_memory(self):
        """Get Redis memory usage"""
        try:
            redis = RedisManager(port=16379)
            info = redis.redis_client.info('memory')
            used_mb = info.get('used_memory', 0) / 1024 / 1024
            max_mb = int(redis.redis_client.config_get('maxmemory')['maxmemory']) / 1024 / 1024
            return used_mb, max_mb
        except:
            return 0, 512  # Default max
    
    def check_memory(self):
        """Check total memory usage"""
        print("="*60)
        print("NSFW Bot Memory Usage Report")
        print("="*60)
        
        # Get Python processes
        python_mem, python_procs = self.get_process_memory('python')
        print(f"\nPython Processes: {len(python_procs)}")
        for proc in python_procs:
            print(f"  PID {proc['pid']}: {proc['name']} - {proc['memory_mb']:.1f}MB")
        print(f"  Total Python: {python_mem:.1f}MB")
        
        # Get Node processes
        node_mem, node_procs = self.get_process_memory('node')
        print(f"\nNode Processes: {len(node_procs)}")
        for proc in node_procs:
            print(f"  PID {proc['pid']}: {proc['name']} - {proc['memory_mb']:.1f}MB")
        print(f"  Total Node: {node_mem:.1f}MB")
        
        # Get Redis memory
        redis_used, redis_max = self.get_redis_memory()
        print(f"\nRedis Memory:")
        print(f"  Used: {redis_used:.1f}MB / {redis_max:.1f}MB")
        
        # Total
        total_mem_mb = python_mem + node_mem + redis_used
        total_mem_gb = total_mem_mb / 1024
        
        print(f"\n{'='*60}")
        print(f"TOTAL PROJECT MEMORY: {total_mem_mb:.1f}MB ({total_mem_gb:.2f}GB)")
        print(f"Memory Limit: {self.max_memory_gb}GB")
        print(f"{'='*60}")
        
        # Status
        if total_mem_gb > self.critical_threshold:
            print("❌ CRITICAL: Memory usage exceeds critical threshold!")
            print("   Action: Running emergency cleanup...")
            self.emergency_cleanup()
        elif total_mem_gb > self.warning_threshold:
            print("⚠️  WARNING: Memory usage high!")
            print("   Consider running cleanup: python3 utils/cleanup.py")
        else:
            print("✅ OK: Memory usage within limits")
        
        return {
            'total_mb': total_mem_mb,
            'total_gb': total_mem_gb,
            'python_mb': python_mem,
            'node_mb': node_mem,
            'redis_mb': redis_used,
            'status': 'critical' if total_mem_gb > self.critical_threshold else 
                     'warning' if total_mem_gb > self.warning_threshold else 'ok'
        }
    
    def emergency_cleanup(self):
        """Emergency cleanup when memory is critical"""
        print("\nRunning emergency cleanup...")
        
        try:
            # Run cleanup script
            subprocess.run([sys.executable, 'utils/cleanup.py'], 
                          cwd=Path(__file__).parent.parent,
                          timeout=30)
            
            # Force Redis memory cleanup
            redis = RedisManager(port=16379)
            redis.redis_client.memory_purge()
            
            print("Emergency cleanup completed")
        except Exception as e:
            print(f"Emergency cleanup failed: {e}")
    
    def continuous_monitor(self, interval=60):
        """Continuously monitor memory"""
        print(f"Starting continuous monitoring (checking every {interval}s)")
        print("Press Ctrl+C to stop\n")
        
        try:
            while True:
                stats = self.check_memory()
                
                # Log to file if critical
                if stats['status'] == 'critical':
                    with open('memory_critical.log', 'a') as f:
                        f.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')} - "
                               f"CRITICAL: {stats['total_mb']:.1f}MB\n")
                
                time.sleep(interval)
                os.system('clear' if os.name != 'nt' else 'cls')
                
        except KeyboardInterrupt:
            print("\nMonitoring stopped")

if __name__ == "__main__":
    monitor = MemoryMonitor()
    
    if len(sys.argv) > 1 and sys.argv[1] == '--continuous':
        interval = int(sys.argv[2]) if len(sys.argv) > 2 else 60
        monitor.continuous_monitor(interval)
    else:
        monitor.check_memory()