#!/usr/bin/env node

const fs = require('fs');
const path = require('path');
const os = require('os');
const { execSync } = require('child_process');

// Detect Claude config file location based on OS
function getClaudeConfigPath() {
  const platform = os.platform();
  const homeDir = os.homedir();

  if (platform === 'darwin') {
    return path.join(homeDir, 'Library/Application Support/Claude/claude_desktop_config.json');
  } else if (platform === 'win32') {
    return path.join(process.env.APPDATA || path.join(homeDir, 'AppData/Roaming'),
      'Claude/claude_desktop_config.json');
  } else {
    // Linux
    return path.join(homeDir, '.config/Claude/claude_desktop_config.json');
  }
}

// Check if Docker is available
function checkDockerAvailable() {
  try {
    execSync('docker --version', { stdio: 'ignore' });
    return true;
  } catch {
    return false;
  }
}

function fail(message) {
  console.error(`Error: ${message}`);
  process.exit(1);
}

// Read Claude config. An unreadable or invalid file is an error, never silently replaced.
function readClaudeConfig(configPath) {
  if (!fs.existsSync(configPath)) {
    return { mcpServers: {} };
  }
  try {
    return JSON.parse(fs.readFileSync(configPath, 'utf8'));
  } catch (error) {
    fail(`Cannot read ${configPath}: ${error.message}`);
  }
}

// Write Claude config
function writeClaudeConfig(configPath, config) {
  try {
    fs.mkdirSync(path.dirname(configPath), { recursive: true });
    fs.writeFileSync(configPath, JSON.stringify(config, null, 2));
    return true;
  } catch (error) {
    console.error(`Error writing Claude config: ${error.message}`);
    return false;
  }
}

// Parse "--flag value" / "--flag" arguments that follow the command word
function parseOptions(argv) {
  const opts = { force: false };
  for (let i = 0; i < argv.length; i++) {
    const arg = argv[i];
    if (arg === '--force') {
      opts.force = true;
    } else if (arg === '--repo' || arg === '--python' || arg === '--password-env') {
      const value = argv[i + 1];
      if (value === undefined || value.startsWith('--')) {
        fail(`${arg} needs a value.`);
      }
      opts[arg === '--password-env' ? 'passwordEnv' : arg.slice(2)] = value;
      i++;
    } else {
      fail(`Unknown option: ${arg}`);
    }
  }
  return opts;
}

// Register mcp_server/server_fastmcp.py, the same entry README.md documents
function setup(opts) {
  const configPath = getClaudeConfigPath();
  console.log(`Claude config: ${configPath}\n`);

  const config = readClaudeConfig(configPath);
  if (!config.mcpServers) {
    config.mcpServers = {};
  }

  if (config.mcpServers['faulkner-db'] && !opts.force) {
    console.log('Faulkner DB MCP server already configured (use --force to replace it)');
    return;
  }

  if (!opts.repo) {
    fail('--repo <path to your faulkner-db checkout> is required.\n' +
      'Usage: npx faulkner-db-config setup --repo <path> [--python <venv python>] ' +
      '[--password-env NAME] [--force]');
  }
  const serverPath = path.join(path.resolve(opts.repo), 'mcp_server', 'server_fastmcp.py');
  if (!fs.existsSync(serverPath)) {
    fail(`${serverPath} not found. --repo must point at a faulkner-db checkout.`);
  }

  const passwordVar = opts.passwordEnv || 'FALKORDB_PASSWORD';
  const password = process.env[passwordVar];
  if (!password) {
    fail(`Environment variable ${passwordVar} is not set. Export the FalkorDB password ` +
      '(the FALKORDB_PASSWORD value from docker/.env) and run setup again. ' +
      'No password is written without it.');
  }

  let pythonPath = opts.python;
  if (pythonPath) {
    if (!fs.existsSync(pythonPath)) {
      fail(`--python ${pythonPath} does not exist.`);
    }
    pythonPath = path.resolve(pythonPath);
  } else {
    pythonPath = 'python3';
    try {
      execSync('python3 --version', { stdio: 'ignore' });
    } catch {
      try {
        execSync('python --version', { stdio: 'ignore' });
        pythonPath = 'python';
      } catch {
        fail('Python 3.10+ not found. Install Python or pass --python <venv python>.');
      }
    }
  }

  config.mcpServers['faulkner-db'] = {
    command: pythonPath,
    args: [serverPath],
    env: {
      FALKORDB_HOST: 'localhost',
      FALKORDB_PORT: '6380',
      FALKORDB_PASSWORD: password
    }
  };

  if (writeClaudeConfig(configPath, config)) {
    console.log('Faulkner DB MCP server added to Claude config');
    console.log('\nNext steps:');
    console.log('   1. Start FalkorDB: cd docker && docker compose up -d falkordb');
    console.log('   2. Restart Claude Desktop/Code');
    console.log('   3. Verify with: npx faulkner-db-config status\n');
  }
}

// Check status
function status() {
  console.log('Faulkner DB Status\n');

  const configPath = getClaudeConfigPath();
  const config = readClaudeConfig(configPath);

  console.log(`Claude config: ${configPath}`);
  console.log(`Docker available: ${checkDockerAvailable() ? 'Yes' : 'No'}`);
  console.log(`MCP configured: ${config.mcpServers?.['faulkner-db'] ? 'Yes' : 'No'}\n`);

  if (config.mcpServers?.['faulkner-db']) {
    const shown = JSON.parse(JSON.stringify(config.mcpServers['faulkner-db']));
    if (shown.env && shown.env.FALKORDB_PASSWORD) {
      shown.env.FALKORDB_PASSWORD = '***';
    }
    console.log('Configuration:');
    console.log(JSON.stringify(shown, null, 2));
  }
}

// Remove configuration
function remove() {
  console.log('Removing Faulkner DB from Claude config\n');

  const configPath = getClaudeConfigPath();
  const config = readClaudeConfig(configPath);

  if (config.mcpServers?.['faulkner-db']) {
    delete config.mcpServers['faulkner-db'];
    if (writeClaudeConfig(configPath, config)) {
      console.log('Faulkner DB removed from Claude config');
      console.log('   Restart Claude Desktop/Code for changes to take effect.\n');
    }
  } else {
    console.log('Faulkner DB was not configured\n');
  }
}

// Main
const args = process.argv.slice(2);

if (args[0] === '--check-only') {
  // Silent check for postinstall
  let configured = false;
  try {
    const configPath = getClaudeConfigPath();
    configured = fs.existsSync(configPath) &&
      !!JSON.parse(fs.readFileSync(configPath, 'utf8')).mcpServers?.['faulkner-db'];
  } catch {
    configured = false;
  }
  process.exit(configured ? 0 : 1);
}

const hasCommand = args[0] !== undefined && !args[0].startsWith('--');
const command = hasCommand ? args[0] : 'setup';
const rest = hasCommand ? args.slice(1) : args;

switch (command) {
  case 'setup':
    setup(parseOptions(rest));
    break;
  case 'status':
    status();
    break;
  case 'remove':
    remove();
    break;
  default:
    console.log('Usage: npx faulkner-db-config setup --repo <path> [--python <path>] ' +
      '[--password-env NAME] [--force] | status | remove');
    process.exit(1);
}
