#!/usr/bin/env node

const { spawn, exec, execSync } = require('child_process');
const fs = require('fs');
const path = require('path');
const readline = require('readline');

// ANSI color codes
const colors = {
    reset: '\x1b[0m',
    bright: '\x1b[1m',
    red: '\x1b[31m',
    green: '\x1b[32m',
    yellow: '\x1b[33m',
    blue: '\x1b[34m',
    magenta: '\x921b[35m',
    cyan: '\x1b[36m'
};

const log = {
    info: (msg) => console.log(`${colors.blue}ℹ${colors.reset} ${msg}`),
    success: (msg) => console.log(`${colors.green}✓${colors.reset} ${msg}`),
    error: (msg) => console.log(`${colors.red}✗${colors.reset} ${msg}`),
    warn: (msg) => console.log(`${colors.yellow}⚠${colors.reset} ${msg}`),
    header: (msg) => console.log(`\n${colors.bright}${colors.cyan}${msg}${colors.reset}`)
};

// Process tracking
let redisProcess = null;
let botProcess = null;
let isShuttingDown = false;

// Configuration
const REDIS_PORT = 16379;
const PYTHON_CMD = process.platform === 'win32' ? 'python' : 'python3';
const VENV_PATH = path.join(__dirname, 'venv');
const VENV_PYTHON = path.join(VENV_PATH, process.platform === 'win32' ? 'Scripts/python.exe' : 'bin/python');

// Check if command exists
function commandExists(command) {
    try {
        execSync(`which ${command} 2>/dev/null || where ${command} 2>nul`);
        return true;
    } catch {
        return false;
    }
}

// Check if port is in use
function isPortInUse(port) {
    try {
        execSync(`lsof -i :${port} 2>/dev/null || netstat -an | grep :${port} 2>nul`, { stdio: 'pipe' });
        return true;
    } catch {
        return false;
    }
}

// Create directories if they don't exist
function createDirectories() {
    const dirs = ['redis_data', 'logs', 'e621_exports', 'database', 'utils'];
    dirs.forEach(dir => {
        const dirPath = path.join(__dirname, dir);
        if (!fs.existsSync(dirPath)) {
            fs.mkdirSync(dirPath, { recursive: true });
            log.success(`Created directory: ${dir}`);
        }
    });
}

// Check and install system dependencies
async function checkSystemDependencies() {
    log.header('Checking System Dependencies');
    
    // Check Python
    if (!commandExists(PYTHON_CMD)) {
        log.error(`Python not found! Please install Python 3.8+`);
        log.info(`Ubuntu/Debian: sudo apt-get install python3 python3-pip python3-venv`);
        process.exit(1);
    }
    log.success('Python found');
    
    // Check Redis
    if (!commandExists('redis-server')) {
        log.warn('Redis not installed. Installing...');
        try {
            execSync('sudo apt-get update && sudo apt-get install -y redis-server redis-tools', { stdio: 'inherit' });
            log.success('Redis installed successfully');
        } catch (error) {
            log.error('Failed to install Redis automatically');
            log.info('Please install manually: sudo apt-get install redis-server redis-tools');
            process.exit(1);
        }
    }
    log.success('Redis found');
}

// Setup Python virtual environment
async function setupPythonEnvironment() {
    log.header('Setting Up Python Environment');
    
    // Create venv if it doesn't exist
    if (!fs.existsSync(VENV_PATH)) {
        log.info('Creating virtual environment...');
        try {
            execSync(`${PYTHON_CMD} -m venv venv`, { stdio: 'inherit' });
            log.success('Virtual environment created');
        } catch (error) {
            log.error('Failed to create virtual environment');
            process.exit(1);
        }
    } else {
        log.success('Virtual environment exists');
    }
    
    // Install Python requirements
    log.info('Installing Python dependencies...');
    try {
        execSync(`${VENV_PYTHON} -m pip install --upgrade pip`, { stdio: 'pipe' });
        execSync(`${VENV_PYTHON} -m pip install -r requirements.txt`, { stdio: 'pipe' });
        log.success('Python dependencies installed');
    } catch (error) {
        log.error('Failed to install Python dependencies');
        console.error(error.toString());
        process.exit(1);
    }
}

// Check .env file
function checkEnvFile() {
    log.header('Checking Configuration');
    
    const envPath = path.join(__dirname, '.env');
    if (!fs.existsSync(envPath)) {
        log.error('.env file not found!');
        log.info('Creating .env template...');
        
        const envTemplate = `# Telegram Bot Configuration
BOT_TOKEN=your_bot_token_here
CHAT_ID=your_chat_id_here
TOPIC_ID=optional_topic_id

# Optional: Admin username for sync command
ADMIN_USERNAME=your_telegram_username
`;
        
        fs.writeFileSync(envPath, envTemplate);
        log.warn('Please edit .env file with your Telegram credentials');
        log.info('Get your bot token from @BotFather on Telegram');
        log.info('Run "npm run chat-id" after setting BOT_TOKEN to get your CHAT_ID');
        process.exit(0);
    }
    
    // Check if env is configured
    const envContent = fs.readFileSync(envPath, 'utf8');
    if (envContent.includes('your_bot_token_here')) {
        log.error('.env file not configured!');
        log.info('Please edit .env file with your actual Telegram credentials');
        process.exit(1);
    }
    
    log.success('Configuration file found');
}

// Start Redis
function startRedis() {
    return new Promise((resolve, reject) => {
        log.header('Starting Redis Server');
        
        // Check if Redis is already running and reuse it
        if (isPortInUse(REDIS_PORT)) {
            // Try to ping existing Redis
            exec(`redis-cli -p ${REDIS_PORT} ping`, (error, stdout) => {
                if (!error && stdout.trim() === 'PONG') {
                    log.success(`Redis already running on port ${REDIS_PORT} - reusing it`);
                    // Save data first
                    exec(`redis-cli -p ${REDIS_PORT} BGSAVE`, () => {
                        resolve();
                    });
                } else {
                    log.warn(`Port ${REDIS_PORT} is in use but not responding, killing...`);
                    // Save then kill
                    exec(`redis-cli -p ${REDIS_PORT} BGSAVE 2>/dev/null`, () => {
                        setTimeout(() => {
                            exec(`redis-cli -p ${REDIS_PORT} shutdown save 2>/dev/null`, () => {
                                exec(`lsof -ti :${REDIS_PORT} | xargs -r kill -9 2>/dev/null`, () => {
                                    log.info('Starting fresh Redis...');
                                    setTimeout(() => startRedisProcess(resolve, reject), 2000);
                                });
                            });
                        }, 1000);
                    });
                }
            });
        } else {
            startRedisProcess(resolve, reject);
        }
    });
}

function startRedisProcess(resolve, reject) {
    log.info(`Starting Redis on port ${REDIS_PORT}...`);
    
    redisProcess = spawn('redis-server', ['redis.conf'], {
        cwd: __dirname,
        stdio: ['ignore', 'pipe', 'pipe']
    });
    
    // Log Redis output for debugging
    redisProcess.stdout.on('data', (data) => {
        const output = data.toString().trim();
        if (output && !output.includes('WARNING')) {
            console.log(`  Redis: ${output}`);
        }
    });
    
    redisProcess.stderr.on('data', (data) => {
        log.error(`Redis error: ${data.toString().trim()}`);
    });
    
    redisProcess.on('error', (error) => {
        log.error(`Failed to start Redis: ${error.message}`);
        reject(error);
    });
    
    redisProcess.on('exit', (code, signal) => {
        if (code !== null && code !== 0) {
            log.error(`Redis exited with code ${code}`);
        }
    });
    
    // Wait for Redis to be ready
    let attempts = 0;
    const checkRedis = setInterval(() => {
        exec(`redis-cli -p ${REDIS_PORT} ping`, (error, stdout) => {
            attempts++;
            if (!error && stdout.trim() === 'PONG') {
                clearInterval(checkRedis);
                log.success(`Redis started successfully on port ${REDIS_PORT}`);
                resolve();
            } else if (attempts > 20) {  // Increased attempts
                clearInterval(checkRedis);
                log.error('Redis failed to start after 20 attempts');
                reject(new Error('Redis startup timeout'));
            }
        });
    }, 500);
}

// Sync database with e621
function syncDatabase(callback) {
    log.header('🔄 Automatic Database Sync');
    log.info('Downloading 5+ years of e621 data (filtered by your tags)');
    log.info('This one-time process takes 30-60 minutes');
    log.info('The bot will start automatically when complete');
    console.log('');
    
    const startTime = Date.now();
    let lastProgress = '';
    let postsDownloaded = 0;
    
    // Start the sync process
    const syncProcess = spawn(VENV_PYTHON, [
        'initial_db_sync.py',
        '--years', '5',  // 5 years of data
        '--limit', '100000',  // Limit to 100k posts max
        '--no-confirm'  // Skip confirmation prompt for automated run
    ], {
        stdio: ['ignore', 'pipe', 'pipe'],
        cwd: __dirname
    });
    
    // Handle stdout (progress updates)
    syncProcess.stdout.on('data', (data) => {
        const output = data.toString();
        const lines = output.split('\n').filter(line => line.trim());
        
        lines.forEach(line => {
            // Track different types of progress
            if (line.includes('📥 Processing') || line.includes('Downloading')) {
                // Extract date from the line
                const dateMatch = line.match(/\d{4}-\d{2}-\d{2}/);
                if (dateMatch && dateMatch[0] !== lastProgress) {
                    lastProgress = dateMatch[0];
                    process.stdout.write(`\r  📅 Processing: ${dateMatch[0]} - ${postsDownloaded.toLocaleString()} posts found...`);
                }
            } else if (line.includes('Processed:')) {
                const match = line.match(/Processed:\s*(\d+)/);
                if (match) {
                    postsDownloaded = parseInt(match[1]);
                }
            } else if (line.includes('Current database:') || line.includes('posts in database')) {
                const match = line.match(/(\d+)\s*posts/);
                if (match) {
                    const count = parseInt(match[1]);
                    console.log('');  // New line after progress
                    log.info(`📊 Database size: ${count.toLocaleString()} posts`);
                }
            } else if (line.includes('✅') || line.includes('COMPLETE')) {
                console.log('');  // New line
                log.success(line.replace(/[✅🎉]/g, '').trim());
            } else if (line.includes('No data available')) {
                // Skip these messages to reduce clutter
                return;
            } else if (line.includes('Filtered out:') || line.includes('Blacklisted:')) {
                // Show filtering stats briefly
                if (line.includes('Filtered out:')) {
                    const match = line.match(/(\d+)/);
                    if (match && parseInt(match[1]) > 0) {
                        process.stdout.write(` [filtered: ${match[1]}]`);
                    }
                }
            }
        });
    });
    
    // Handle stderr (errors and warnings)
    syncProcess.stderr.on('data', (data) => {
        const output = data.toString().trim();
        if (output && !output.includes('INFO')) {
            log.warn(`Sync: ${output}`);
        }
    });
    
    // Handle process completion
    syncProcess.on('close', (code) => {
        const duration = Math.round((Date.now() - startTime) / 1000 / 60);
        
        if (code === 0) {
            log.success(`✨ Database sync completed in ${duration} minutes!`);
            log.info('Your database is now populated with filtered e621 content');
            
            // Re-check database stats after sync
            checkDatabaseStats(() => {
                callback();
            });
        } else {
            log.error(`Sync process exited with code ${code}`);
            log.info('The bot will continue with the current database state');
            callback();
        }
    });
    
    // Handle process errors
    syncProcess.on('error', (error) => {
        log.error(`Failed to start sync: ${error.message}`);
        callback();
    });
}

// Run cleanup to manage memory
function runCleanup() {
    return new Promise((resolve) => {
        exec(`${VENV_PYTHON} utils/cleanup.py`, { timeout: 30000 }, (error, stdout, stderr) => {
            if (!error) {
                const lines = stdout.split('\n').filter(line => line.trim());
                lines.forEach(line => {
                    if (line.includes('Freed') || line.includes('Deleted')) {
                        log.success(line.trim());
                    } else if (line.includes('TOTAL:')) {
                        log.info(line.trim());
                    }
                });
            } else {
                log.warn('Cleanup had issues but continuing...');
            }
            resolve();
        });
    });
}

// Run auto-fix to ensure database has matching posts
function runAutoFix(callback) {
    log.header('🔧 Auto-Fix Database');
    log.info('Ensuring database has posts matching your tags...');
    
    const fixProcess = spawn(VENV_PYTHON, ['utils/auto_fix.py'], {
        cwd: __dirname,
        stdio: ['ignore', 'pipe', 'pipe']
    });
    
    fixProcess.stdout.on('data', (data) => {
        const output = data.toString();
        const lines = output.split('\n').filter(line => line.trim());
        
        lines.forEach(line => {
            if (line.includes('✅')) {
                log.success(line.replace('✅', '').trim());
            } else if (line.includes('❌')) {
                log.error(line.replace('❌', '').trim());
            } else if (line.includes('🔧')) {
                log.info(line.replace('🔧', '').trim());
            } else if (line.includes('Database now has')) {
                log.info(line);
            }
        });
    });
    
    fixProcess.stderr.on('data', (data) => {
        const output = data.toString().trim();
        if (output && !output.includes('INFO')) {
            log.warn(`Auto-fix: ${output}`);
        }
    });
    
    fixProcess.on('close', (code) => {
        if (code === 0) {
            log.success('Database is ready for auto-posting!');
        } else {
            log.warn('Auto-fix had issues but continuing...');
        }
        
        if (callback) callback();
    });
    
    fixProcess.on('error', (error) => {
        log.error(`Failed to run auto-fix: ${error.message}`);
        if (callback) callback();
    });
}

// Run background sync to get more content (continuous)
function runBackgroundSync() {
    const syncProcess = spawn(VENV_PYTHON, ['sync_with_tags.py', '--continuous'], {
        cwd: __dirname,
        stdio: ['ignore', 'pipe', 'pipe'],
        detached: true
    });
    
    syncProcess.stdout.on('data', (data) => {
        const output = data.toString().trim();
        if (output.includes('Stored') || output.includes('complete') || output.includes('Filtered')) {
            log.info(`Sync: ${output}`);
        }
    });
    
    syncProcess.on('exit', (code) => {
        if (code !== 0) {
            log.info('Background sync stopped, restarting in 60 seconds...');
            setTimeout(runBackgroundSync, 60000);
        }
    });
    
    syncProcess.unref(); // Let it run independently
    
    log.info('Background sync started (continuous mode)');
}

// Check tag coverage in database
function checkTagCoverage(callback) {
    log.header('Checking Tag Coverage');
    
    exec(`${VENV_PYTHON} utils/check_tag_coverage.py`, (error, stdout) => {
        if (error) {
            log.warn('Could not check tag coverage, continuing...');
            if (callback) callback();
            return;
        }
        
        try {
            const result = JSON.parse(stdout);
            
            if (result.error) {
                log.warn(`Tag check error: ${result.error}`);
                if (callback) callback();
                return;
            }
            
            log.info(`Checked ${result.sample_size} posts for tag matches`);
            log.info(`Found ~${result.estimated_matching} posts matching your tags`);
            
            if (result.needs_sync) {
                log.warn(`Tag sync needed: ${result.reason}`);
                
                // Do a quick sync first for immediate posts
                log.info('Fetching a few posts for immediate use...');
                exec(`${VENV_PYTHON} quick_sync.py`, { timeout: 30000 }, (error, stdout, stderr) => {
                    if (!error) {
                        log.success('Quick sync completed');
                    }
                    
                    // Schedule full sync in background
                    log.info('Full sync will run in background after bot starts...');
                    setTimeout(() => {
                        log.info('Starting background sync of posts from e621 API...');
                        syncTagsFromAPI(() => {
                            log.success('Background sync completed');
                        });
                    }, 10000); // Start full sync 10 seconds after bot starts
                    
                    if (callback) callback(); // Continue with bot startup
                });
            } else {
                log.success('Database has sufficient posts matching your tags');
                if (callback) callback();
            }
        } catch (e) {
            log.warn('Could not parse tag coverage results');
            if (callback) callback();
        }
    });
}

// Sync posts matching configured tags from API
function syncTagsFromAPI(callback) {
    log.header('🔄 Syncing Posts from e621 API');
    log.info('Fetching posts matching your configured tags');
    log.info('This will run in background (max 2 minutes)...');
    
    const startTime = Date.now();
    let lastUpdate = '';
    let syncTimeout = null;
    
    const syncProcess = spawn(VENV_PYTHON, ['sync_with_tags.py'], {
        cwd: __dirname,
        stdio: ['ignore', 'pipe', 'pipe']
    });
    
    // Kill sync after 3 minutes if still running
    syncTimeout = setTimeout(() => {
        if (syncProcess && !syncProcess.killed) {
            log.warn('Sync taking too long, stopping...');
            syncProcess.kill('SIGTERM');
        }
    }, 180000); // 3 minutes max
    
    syncProcess.stdout.on('data', (data) => {
        const output = data.toString();
        const lines = output.split('\n').filter(line => line.trim());
        
        lines.forEach(line => {
            // Show progress
            if (line.includes('Fetching posts for:')) {
                const tagMatch = line.match(/Fetching posts for:\s*(.+)/);
                if (tagMatch) {
                    process.stdout.write(`\r  📥 Fetching: ${tagMatch[1]}...`);
                }
            } else if (line.includes('Stored') && line.includes('posts')) {
                const countMatch = line.match(/Stored\s*(\d+)\s*posts/);
                if (countMatch) {
                    process.stdout.write(` ✓ ${countMatch[1]} posts`);
                    console.log('');
                }
            } else if (line.includes('✅ Sync complete')) {
                console.log('');
                log.success('Tag sync completed!');
            } else if (line.includes('Added') && line.includes('new posts')) {
                const match = line.match(/Added\s*(\d+)\s*new posts/);
                if (match) {
                    log.info(`Added ${match[1]} new posts to database`);
                }
            } else if (line.includes('Total posts in database:')) {
                const match = line.match(/Total posts in database:\s*(\d+)/);
                if (match) {
                    log.success(`Database now contains ${parseInt(match[1]).toLocaleString()} posts`);
                }
            }
        });
    });
    
    syncProcess.stderr.on('data', (data) => {
        const output = data.toString().trim();
        if (output && !output.includes('INFO')) {
            log.warn(`Sync: ${output}`);
        }
    });
    
    syncProcess.on('close', (code) => {
        const duration = Math.round((Date.now() - startTime) / 1000);
        
        // Clear timeout if process ended
        if (syncTimeout) {
            clearTimeout(syncTimeout);
        }
        
        if (code === 0) {
            log.success(`✨ Posts synced successfully in ${duration} seconds!`);
            log.info('Your database now has posts matching your configured tags');
        } else if (code === null) {
            log.warn('Sync process was terminated');
            log.info('The bot will continue with existing database content');
        } else {
            log.warn(`Sync process exited with code ${code}`);
            log.info('The bot will continue with existing database content');
        }
        
        if (callback) callback();
    });
    
    syncProcess.on('error', (error) => {
        log.error(`Failed to start sync: ${error.message}`);
        if (callback) callback();
    });
}

// Check database stats (helper function)
function checkDatabaseStats(callback) {
    const scriptPath = path.join(__dirname, '.temp_check_stats.py');
    const checkScript = `import sys
import os
sys.path.append('${__dirname}')

from database.redis_manager import RedisManager

try:
    redis = RedisManager()
    stats = redis.get_stats()
    print(f"Total posts: {stats.get('total_posts', 0):,}")
    print(f"Blacklisted: {stats.get('blacklisted_posts', 0):,}")
    print(f"Database size: {stats.get('database_size', 'Unknown')}")
except Exception as e:
    print(f"Error: {e}")
`;
    
    fs.writeFileSync(scriptPath, checkScript);
    
    exec(`${VENV_PYTHON} ${scriptPath}`, (error, stdout) => {
        try { fs.unlinkSync(scriptPath); } catch(e) {}
        
        if (!error && stdout) {
            const lines = stdout.trim().split('\n');
            lines.forEach(line => {
                if (line.startsWith('Total posts:')) {
                    log.success(line);
                } else if (line.trim()) {
                    log.info(line);
                }
            });
        }
        
        if (callback) callback();
    });
}

// Check database status
async function checkDatabase() {
    return new Promise((resolve) => {
        log.header('Checking Database Status');
        
        // Write Python script to temp file to avoid shell interpretation issues
        const scriptPath = path.join(__dirname, '.temp_check_db.py');
        const checkScript = `import sys
import os
sys.path.append('${__dirname}')

from database.redis_manager import RedisManager

try:
    redis = RedisManager()
    stats = redis.get_stats()
    print(f"total_posts:{stats.get('total_posts', 0)}")
    print(f"blacklisted:{stats.get('blacklisted_posts', 0)}")
    print(f"database_size:{stats.get('database_size', 'Unknown')}")
except Exception as e:
    print(f"error:{e}")
`;
        
        fs.writeFileSync(scriptPath, checkScript);
        
        exec(`${VENV_PYTHON} ${scriptPath}`, (error, stdout) => {
            // Clean up temp file
            try { fs.unlinkSync(scriptPath); } catch(e) {}
            if (error) {
                log.error('Failed to check database');
                console.error(error);
            } else {
                const lines = stdout.trim().split('\n');
                const stats = {};
                lines.forEach(line => {
                    const [key, value] = line.split(':');
                    stats[key] = value;
                });
                
                if (stats.total_posts && parseInt(stats.total_posts) > 0) {
                    const postCount = parseInt(stats.total_posts);
                    log.success(`Database contains ${postCount.toLocaleString()} posts`);
                    log.info(`Blacklisted: ${stats.blacklisted || 0}`);
                    log.info(`Size: ${stats.database_size || 'Unknown'}`);
                    
                    // Skip auto-fix - we have enough posts
                    log.success('Skipping auto-fix - database has sufficient posts');
                    // Schedule background sync after bot starts
                    setTimeout(() => {
                        log.info('Starting background sync for more content...');
                        runBackgroundSync();
                    }, 30000); // 30 seconds after startup
                    resolve();
                } else {
                    log.warn('Database is empty');
                    log.info('Getting initial posts for immediate use...');
                    
                    // Run auto-fix to get initial posts quickly
                    runAutoFix(() => {
                        // Schedule full sync in background after bot starts
                        setTimeout(() => {
                            log.info('Starting background sync for more content...');
                            runBackgroundSync();
                        }, 30000); // 30 seconds after startup
                        resolve();
                    });
                }
            }
            resolve();
        });
    });
}

// Start the bot
function startBot() {
    log.header('Starting Telegram Bot');
    
    botProcess = spawn(VENV_PYTHON, ['nsfw_bot_redis.py'], {
        stdio: 'inherit',
        env: { 
            ...process.env,
            PYTHONMALLOC: 'malloc',
            // Python memory optimization
            PYTHONOPTIMIZE: '2'
        }
    });
    
    botProcess.on('error', (error) => {
        log.error(`Bot error: ${error.message}`);
    });
    
    botProcess.on('exit', (code) => {
        if (!isShuttingDown) {
            log.error(`Bot exited with code ${code}`);
            if (code !== 0) {
                log.info('Restarting bot in 5 seconds...');
                setTimeout(startBot, 5000);
            }
        }
    });
    
    log.success('Bot started successfully');
    log.info('Press Ctrl+C to stop');
}

// Cleanup on exit
function cleanup(signal) {
    if (isShuttingDown) return;
    isShuttingDown = true;
    
    console.log('\n');
    log.header('Shutting Down');
    
    let cleanupTasks = 0;
    let cleanupComplete = 0;
    
    const checkComplete = () => {
        cleanupComplete++;
        if (cleanupComplete >= cleanupTasks) {
            log.success('Shutdown complete');
            process.exit(0);
        }
    };
    
    // Stop bot
    if (botProcess) {
        cleanupTasks++;
        log.info('Stopping bot...');
        botProcess.kill('SIGTERM');
        // Give bot time to shut down gracefully
        setTimeout(() => {
            if (botProcess) {
                botProcess.kill('SIGKILL');
            }
            checkComplete();
        }, 2000);
    }
    
    // Only stop Redis if we started it ourselves
    if (redisProcess) {
        cleanupTasks++;
        log.info('Stopping our Redis instance...');
        try {
            redisProcess.kill('SIGTERM');
            setTimeout(() => {
                if (redisProcess) {
                    redisProcess.kill('SIGKILL');
                }
                log.success('Our Redis instance stopped');
                checkComplete();
            }, 500);
        } catch (e) {
            // Process might already be dead
            checkComplete();
        }
    } else {
        // We're using external Redis, just save the data
        log.info('Saving Redis data...');
        exec(`redis-cli -p ${REDIS_PORT} BGSAVE 2>/dev/null`, () => {
            log.success('Redis data saved');
        });
    }
    
    // If no cleanup tasks, exit immediately
    if (cleanupTasks === 0) {
        log.success('Shutdown complete');
        process.exit(0);
        return;
    }
    
    // Force exit after 5 seconds if cleanup hangs
    setTimeout(() => {
        log.warn('Forcing exit...');
        process.exit(0);
    }, 5000);
}

// Main function
async function main() {
    console.clear();
    console.log(`${colors.bright}${colors.cyan}
╔══════════════════════════════════════╗
║   E621 Telegram Bot - Redis Edition  ║
║     Memory Limited to 2GB Total      ║
╚══════════════════════════════════════╝${colors.reset}`);
    
    try {
        // Setup signal handlers
        process.on('SIGINT', () => cleanup('SIGINT'));
        process.on('SIGTERM', () => cleanup('SIGTERM'));
        
        // Handle uncaught errors
        process.on('uncaughtException', (error) => {
            log.error(`Uncaught error: ${error.message}`);
            cleanup('uncaughtException');
        });
        
        // Handle unhandled promise rejections
        process.on('unhandledRejection', (reason, promise) => {
            log.error(`Unhandled rejection: ${reason}`);
            cleanup('unhandledRejection');
        });
        
        // Run cleanup first to free memory
        log.header('Memory Management');
        log.info('Running cleanup to ensure 2GB memory limit...');
        await runCleanup();
        
        // Run setup steps
        await checkSystemDependencies();
        createDirectories();
        checkEnvFile();
        await setupPythonEnvironment();
        await startRedis();
        await checkDatabase();
        
        // Start the bot
        startBot();
        
        // Keep process alive
        process.stdin.resume();
        
    } catch (error) {
        log.error(`Fatal error: ${error.message}`);
        console.error(error);
        process.exit(1);
    }
}

// Run if called directly
if (require.main === module) {
    main();
}