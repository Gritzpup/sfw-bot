#!/usr/bin/env node

const { execSync } = require('child_process');
const fs = require('fs');
const path = require('path');
const readline = require('readline');

const colors = {
    reset: '\x1b[0m',
    bright: '\x1b[1m',
    green: '\x1b[32m',
    yellow: '\x1b[33m',
    blue: '\x1b[34m',
    cyan: '\x1b[36m'
};

const rl = readline.createInterface({
    input: process.stdin,
    output: process.stdout
});

function question(query) {
    return new Promise(resolve => rl.question(query, resolve));
}

async function main() {
    console.log(`${colors.bright}${colors.cyan}
╔════════════════════════════════╗
║   E621 Bot - Initial Setup     ║
╚════════════════════════════════╝${colors.reset}\n`);

    // Check if .env exists
    const envPath = path.join(__dirname, '.env');
    let envContent = '';
    
    if (fs.existsSync(envPath)) {
        console.log(`${colors.yellow}⚠ .env file already exists${colors.reset}`);
        const overwrite = await question('Do you want to reconfigure it? (y/n): ');
        if (overwrite.toLowerCase() !== 'y') {
            console.log('Setup cancelled');
            rl.close();
            return;
        }
    }

    console.log('\n📋 Please provide the following information:\n');

    // Get bot token
    const botToken = await question('Telegram Bot Token (from @BotFather): ');
    if (!botToken) {
        console.log(`${colors.yellow}⚠ Bot token is required!${colors.reset}`);
        rl.close();
        return;
    }

    // Get chat ID
    console.log('\n💡 To get your Chat ID:');
    console.log('   1. Start a chat with your bot');
    console.log('   2. Send any message');
    console.log('   3. Run: npm run chat-id\n');
    
    const chatId = await question('Chat ID (or press Enter to get it later): ');
    
    // Get topic ID
    const topicId = await question('Topic ID (optional, press Enter to skip): ');
    
    // Get admin username
    const adminUsername = await question('Your Telegram username (for admin commands): ');

    // Create .env file
    envContent = `# Telegram Bot Configuration
BOT_TOKEN=${botToken}
CHAT_ID=${chatId || 'your_chat_id_here'}
TOPIC_ID=${topicId || ''}

# Admin username for sync command
ADMIN_USERNAME=${adminUsername || 'your_username'}
`;

    fs.writeFileSync(envPath, envContent);
    console.log(`\n${colors.green}✓ .env file created successfully${colors.reset}`);

    // Check config.json
    const configPath = path.join(__dirname, 'config.json');
    if (!fs.existsSync(configPath)) {
        console.log(`\n${colors.yellow}⚠ config.json not found${colors.reset}`);
        console.log('Using default configuration...');
    } else {
        console.log(`\n${colors.green}✓ config.json found${colors.reset}`);
        const editConfig = await question('Do you want to edit search tags? (y/n): ');
        if (editConfig.toLowerCase() === 'y') {
            console.log('\nEdit config.json manually to set your preferred tags');
            console.log('Current tags are in: tags.combinations array');
        }
    }

    // Ask about initial sync
    console.log('\n📦 Database Sync Options:');
    console.log('1. Quick sync (7 days) - ~5-10 minutes');
    console.log('2. Standard sync (30 days) - ~15-20 minutes');
    console.log('3. Full sync (1 year) - ~30-60 minutes');
    console.log('4. Skip for now');
    
    const syncChoice = await question('\nChoose sync option (1-4): ');
    
    switch(syncChoice) {
        case '1':
            console.log('\n🔄 Starting 7-day sync...');
            execSync('npm run sync', { stdio: 'inherit' });
            break;
        case '2':
            console.log('\n🔄 Starting 30-day sync...');
            execSync('python3 initial_db_sync.py --days 30', { stdio: 'inherit' });
            break;
        case '3':
            console.log('\n🔄 Starting 1-year sync...');
            execSync('npm run sync:full', { stdio: 'inherit' });
            break;
        default:
            console.log('Skipping initial sync');
    }

    // Setup cron job
    console.log('\n⏰ Daily Sync Setup:');
    const setupCron = await question('Do you want to set up automatic daily syncing? (y/n): ');
    if (setupCron.toLowerCase() === 'y') {
        const cronLine = `0 3 * * * ${path.join(__dirname, 'daily_sync.sh')}`;
        console.log('\nAdd this line to your crontab:');
        console.log(`${colors.cyan}${cronLine}${colors.reset}`);
        console.log('\nRun: crontab -e');
    }

    console.log(`\n${colors.bright}${colors.green}✅ Setup Complete!${colors.reset}`);
    console.log('\nYou can now run the bot with:');
    console.log(`${colors.cyan}npm run dev${colors.reset}`);
    
    if (!chatId) {
        console.log(`\n${colors.yellow}Remember to get your Chat ID:${colors.reset}`);
        console.log('1. Start the bot: npm run dev');
        console.log('2. Send a message to your bot');
        console.log('3. The Chat ID will appear in the console');
        console.log('4. Update .env file with the Chat ID');
    }

    rl.close();
}

main().catch(console.error);