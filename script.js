// Token management
let userTokens = 0;
let currentFile = null;
let telegramData = {};

// Initialize when page loads
document.addEventListener('DOMContentLoaded', function() {
    // Get user data from URL or Telegram WebApp
    const urlParams = new URLSearchParams(window.location.search);
    const userId = urlParams.get('user_id') || 'default';
    
    // Check if we're in Telegram WebApp
    if (window.Telegram && Telegram.WebApp) {
        telegramData = Telegram.WebApp.initData || {};
        Telegram.WebApp.expand();
        Telegram.WebApp.BackButton.hide();
        
        // Send data back to bot when needed
        Telegram.WebApp.onEvent('mainButtonClicked', function() {
            Telegram.WebApp.sendData(JSON.stringify({
                action: 'no_tokens',
                user_id: userId
            }));
            Telegram.WebApp.close();
        });
    }
    
    // Load user tokens (in real app - from server)
    loadUserTokens(userId);
    
    // Setup upload area
    setupUploadArea();
});

// Load user tokens from server
async function loadUserTokens(userId) {
    try {
        // In development - use mock data
        // In production - fetch from your API
        const response = await fetch(`/api/user/${userId}/tokens`);
        const data = await response.json();
        
        if (data.success) {
            userTokens = data.tokens;
            updateTokenDisplay();
            
            if (userTokens <= 0) {
                showNoTokens();
            }
        } else {
            // Fallback to mock
            userTokens = 2; // Default 2 tokens for new users
            updateTokenDisplay();
        }
    } catch (error) {
        console.log('Using mock data:', error);
        userTokens = 2;
        updateTokenDisplay();
    }
}

// Update token display
function updateTokenDisplay() {
    document.getElementById('tokenCount').textContent = userTokens;
    
    if (userTokens <= 0) {
        document.getElementById('uploadBtn').disabled = true;
        document.getElementById('uploadBtn').innerHTML = '<i class="fas fa-ban"></i> NO TOKENS';
    } else {
        document.getElementById('uploadBtn').disabled = false;
        document.getElementById('uploadBtn').innerHTML = '<i class="fas fa-bolt"></i> UPLOAD PHOTO';
    }
}

// Setup drag & drop upload
function setupUploadArea() {
    const uploadArea = document.getElementById('uploadArea');
    const fileInput = document.getElementById('fileInput');
    
    // Click to select file
    uploadArea.addEventListener('click', () => {
        if (userTokens > 0) {
            fileInput.click();
        } else {
            showNoTokens();
        }
    });
    
    // File selected
    fileInput.addEventListener('change', (e) => {
        if (e.target.files.length > 0) {
            handleFileSelect(e.target.files[0]);
        }
    });
    
    // Drag & drop events
    ['dragenter', 'dragover', 'dragleave', 'drop'].forEach(eventName => {
        uploadArea.addEventListener(eventName, preventDefaults, false);
    });
    
    function preventDefaults(e) {
        e.preventDefault();
        e.stopPropagation();
    }

    // Real API processing
async function processImage() {
    if (!currentFile || userTokens <= 0) {
        showNoTokens();
        return;
    }
    
    // Show progress
    document.getElementById('progressSection').style.display = 'block';
    document.getElementById('uploadArea').style.display = 'none';
    document.getElementById('uploadBtn').style.display = 'none';
    
    try {
        const formData = new FormData();
        formData.append('photo', currentFile);
        formData.append('user_id', getUserId());
        
        // Show uploading state
        document.querySelector('.progress-header span').textContent = 'Uploading...';
        
        // 1. Upload to our server
        const response = await fetch('/api/process', {
            method: 'POST',
            body: formData
        });
        
        const result = await response.json();
        
        if (!result.success) {
            throw new Error(result.error || 'Upload failed');
        }
        
        // Update tokens
        userTokens = result.tokens_left;
        updateTokenDisplay();
        
        // Show processing state
        document.querySelector('.progress-header span').textContent = 'Processing with AI...';
        document.getElementById('queuePosition').textContent = '#' + result.queue_position;
        document.getElementById('timeLeft').textContent = result.wait_minutes || 3;
        
        // Start progress animation
        let progress = 0;
        const progressFill = document.getElementById('progressFill');
        const progressInterval = setInterval(() => {
            if (progress < 90) {
                progress += 2;
                progressFill.style.width = progress + '%';
            }
        }, 500);
        
        // Poll for task status
        const taskId = result.task_id;
        let statusChecks = 0;
        const maxChecks = 60; // 30 seconds
        
        const checkStatus = async () => {
            if (statusChecks >= maxChecks) {
                clearInterval(progressInterval);
                clearInterval(statusInterval);
                throw new Error('Processing timeout');
            }
            
            statusChecks++;
            
            try {
                const statusResponse = await fetch(`/api/task/${taskId}/status`);
                const statusData = await statusResponse.json();
                
                if (statusData.success) {
                    if (statusData.status === 'completed' && statusData.result_url) {
                        // Done!
                        clearInterval(progressInterval);
                        clearInterval(statusInterval);
                        progressFill.style.width = '100%';
                        
                        setTimeout(() => {
                            showResult(statusData.result_url);
                        }, 1000);
                        
                    } else if (statusData.status === 'failed') {
                        clearInterval(progressInterval);
                        clearInterval(statusInterval);
                        throw new Error(statusData.error || 'Processing failed');
                    }
                    // Otherwise continue waiting
                }
            } catch (error) {
                console.log('Status check error:', error);
            }
        };
        
        // Check every 0.5 seconds
        const statusInterval = setInterval(checkStatus, 500);
        
        // Initial check
        checkStatus();
        
        // If in Telegram WebApp, notify bot
        if (window.Telegram && Telegram.WebApp) {
            Telegram.WebApp.sendData(JSON.stringify({
                action: 'processing_started',
                user_id: getUserId(),
                task_id: taskId,
                queue_position: result.queue_position
            }));
        }
        
    } catch (error) {
        console.error('Processing error:', error);
        alert('Error: ' + error.message);
        resetUI();
    }
}

// Update showResult function
function showResult(imageUrl) {
    document.getElementById('progressSection').style.display = 'none';
    document.getElementById('resultSection').style.display = 'block';
    
    // Set the actual processed image
    const resultImage = document.getElementById('resultImage');
    resultImage.src = imageUrl;
    
    // If no tokens left after processing
    if (userTokens <= 0) {
        // Show message
        document.getElementById('resultSection').innerHTML += `
            <div style="background: #fff3cd; border: 1px solid #ffc107; 
                        border-radius: 10px; padding: 15px; margin-top: 20px;">
                <p style="color: #856404; margin: 0;">
                    <i class="fas fa-exclamation-triangle"></i>
                    No tokens left! Return to bot to invite friends.
                </p>
            </div>
        `;
        
        // In Telegram WebApp - close after delay
        if (window.Telegram && Telegram.WebApp) {
            setTimeout(() => {
                Telegram.WebApp.sendData(JSON.stringify({
                    action: 'no_tokens',
                    user_id: getUserId(),
                    tokens_left: 0
                }));
                Telegram.WebApp.close();
            }, 8000); // 8 seconds
        }
    }
}

// Add function to get bot username from URL
function getBotUsername() {
    // Try to get from URL parameters first
    const urlParams = new URLSearchParams(window.location.search);
    const botParam = urlParams.get('bot');
    
    if (botParam) {
        return botParam;
    }
    
    // Default bot username (change to yours)
    return 'your_ai_bot';
}

// Update showNoTokens function
function showNoTokens() {
    document.getElementById('uploadArea').style.display = 'none';
    document.getElementById('uploadBtn').style.display = 'none';
    document.getElementById('noTokensSection').style.display = 'block';
    
    // Generate referral link
    const botUsername = getBotUsername();
    const userId = getUserId();
    const referralLink = `https://t.me/${botUsername}?start=ref_${userId}`;
    
    const telegramLink = document.getElementById('telegramBotLink');
    telegramLink.href = referralLink;
    telegramLink.dataset.referralLink = referralLink;
    
    // If in Telegram WebApp, add button to send data to bot
    if (window.Telegram && Telegram.WebApp) {
        // Hide the external link button
        telegramLink.style.display = 'none';
        
        // Add button to notify bot
        const buttonContainer = document.querySelector('.no-tokens-container');
        buttonContainer.innerHTML += `
            <button onclick="notifyBotNoTokens()" 
                    style="background: #0088cc; color: white; border: none; 
                           padding: 15px 30px; border-radius: 10px; cursor: pointer; 
                           font-weight: 600; display: inline-flex; align-items: center; 
                           gap: 10px; margin-top: 20px;">
                <i class="fab fa-telegram"></i> Get More Tokens
            </button>
        `;
    }
}

// Function to notify bot about no tokens
function notifyBotNoTokens() {
    if (window.Telegram && Telegram.WebApp) {
        Telegram.WebApp.sendData(JSON.stringify({
            action: 'no_tokens',
            user_id: getUserId(),
            referral_link: `https://t.me/${getBotUsername()}?start=ref_${getUserId()}`
        }));
        Telegram.WebApp.close();
    }
}
    
    ['dragenter', 'dragover'].forEach(eventName => {
        uploadArea.addEventListener(eventName, () => {
            if (userTokens > 0) {
                uploadArea.classList.add('drag-over');
            }
        }, false);
    });
    
    ['dragleave', 'drop'].forEach(eventName => {
        uploadArea.addEventListener(eventName, () => {
            uploadArea.classList.remove('drag-over');
        }, false);
    });
    
    // Handle dropped file
    uploadArea.addEventListener('drop', (e) => {
        const dt = e.dataTransfer;
        const file = dt.files[0];
        
        if (file && file.type.startsWith('image/') && userTokens > 0) {
            handleFileSelect(file);
        } else if (userTokens <= 0) {
            showNoTokens();
        }
    }, false);
}

// Handle selected file
function handleFileSelect(file) {
    if (file.size > 10 * 1024 * 1024) { // 10MB limit
        alert('File too large! Max 10MB.');
        return;
    }
    
    currentFile = file;
    
    // Show preview
    const previewContainer = document.getElementById('previewContainer');
    const reader = new FileReader();
    
    reader.onload = function(e) {
        previewContainer.innerHTML = `
            <img src="${e.target.result}" class="preview-img" alt="Preview">
            <div style="margin-top: 10px; color: #666; font-size: 14px;">
                Selected: ${file.name} (${Math.round(file.size / 1024)}KB)
            </div>
        `;
        previewContainer.style.display = 'block';
    };
    
    reader.readAsDataURL(file);
    
    // Enable upload button
    document.getElementById('uploadBtn').disabled = false;
}

// Process image
async function processImage() {
    if (!currentFile || userTokens <= 0) {
        showNoTokens();
        return;
    }
    
    // Show progress
    document.getElementById('progressSection').style.display = 'block';
    document.getElementById('uploadArea').style.display = 'none';
    document.getElementById('uploadBtn').style.display = 'none';
    
    // Simulate progress
    let progress = 0;
    const progressFill = document.getElementById('progressFill');
    const interval = setInterval(() => {
        progress += 5;
        progressFill.style.width = progress + '%';
        
        if (progress >= 100) {
            clearInterval(interval);
            showResult();
        }
    }, 200);
    
    // In real app - send to your server/API
    try {
        const formData = new FormData();
        formData.append('photo', currentFile);
        formData.append('user_id', getUserId());
        
        const response = await fetch('/api/process', {
            method: 'POST',
            body: formData
        });
        
        const result = await response.json();
        
        if (result.success) {
            // Deduct token
            userTokens--;
            updateTokenDisplay();
            
            // Save result for display
            localStorage.setItem('lastResult', result.image_url);
            
            // Show queue info
            document.getElementById('queuePosition').textContent = '#' + result.queue_position;
            document.getElementById('timeLeft').textContent = result.wait_minutes;
            
            // If in Telegram WebApp, notify bot
            if (window.Telegram && Telegram.WebApp) {
                Telegram.WebApp.sendData(JSON.stringify({
                    action: 'processing_started',
                    user_id: getUserId(),
                    queue_position: result.queue_position
                }));
            }
        } else {
            alert('Error: ' + result.error);
            resetUI();
        }
    } catch (error) {
        console.error('Processing error:', error);
        // For demo - simulate success
        setTimeout(() => {
            userTokens--;
            updateTokenDisplay();
            showResult();
        }, 3000);
    }
}

// Show result
function showResult() {
    document.getElementById('progressSection').style.display = 'none';
    document.getElementById('resultSection').style.display = 'block';
    
    // In real app - show actual processed image
    const resultImage = document.getElementById('resultImage');
    const previewImg = document.querySelector('.preview-img');
    
    if (previewImg) {
        resultImage.src = previewImg.src; // For demo, use original
    } else {
        resultImage.src = 'https://via.placeholder.com/500x500/764ba2/ffffff?text=Processed+Result';
    }
    
    // If no tokens left after processing
    if (userTokens <= 0) {
        // In Telegram WebApp - close and notify bot
        if (window.Telegram && Telegram.WebApp) {
            setTimeout(() => {
                Telegram.WebApp.sendData(JSON.stringify({
                    action: 'no_tokens',
                    user_id: getUserId()
                }));
                Telegram.WebApp.close();
            }, 5000);
        }
    }
}

// Show no tokens message
function showNoTokens() {
    document.getElementById('uploadArea').style.display = 'none';
    document.getElementById('uploadBtn').style.display = 'none';
    document.getElementById('noTokensSection').style.display = 'block';
    
    // Set Telegram bot link if we have WebApp data
    const telegramLink = document.getElementById('telegramBotLink');
    
    // In real app - get this from your server or Telegram data
    const botUsername = getBotUsername(); // You need to implement this
    
    if (botUsername) {
        const userId = getUserId();
        const referralLink = `https://t.me/${botUsername}?start=ref_${userId}`;
        telegramLink.href = referralLink;
        
        // Also store for copy function
        telegramLink.dataset.referralLink = referralLink;
    }
}

// Download result
function downloadResult() {
    const resultImage = document.getElementById('resultImage');
    const link = document.createElement('a');
    link.href = resultImage.src;
    link.download = 'ai-processed-result.jpg';
    document.body.appendChild(link);
    link.click();
    document.body.removeChild(link);
}

// Process another photo
function processAnother() {
    document.getElementById('resultSection').style.display = 'none';
    document.getElementById('uploadArea').style.display = 'block';
    document.getElementById('uploadBtn').style.display = 'block';
    document.getElementById('previewContainer').style.display = 'none';
    document.getElementById('previewContainer').innerHTML = '';
    currentFile = null;
    
    // If no tokens, show no tokens screen
    if (userTokens <= 0) {
        showNoTokens();
    }
}

// Reset UI
function resetUI() {
    document.getElementById('progressSection').style.display = 'none';
    document.getElementById('resultSection').style.display = 'none';
    document.getElementById('noTokensSection').style.display = 'none';
    document.getElementById('uploadArea').style.display = 'block';
    document.getElementById('uploadBtn').style.display = 'block';
    document.getElementById('previewContainer').style.display = 'none';
    document.getElementById('previewContainer').innerHTML = '';
    currentFile = null;
}

// Helper functions
function getUserId() {
    const urlParams = new URLSearchParams(window.location.search);
    return urlParams.get('user_id') || 'demo_user';
}

function getBotUsername() {
    // In real app - get from Telegram WebApp or server
    return 'your_bot_username'; // Replace with your bot username
}

// Copy referral link
function copyInviteLink() {
    const link = document.getElementById('inviteLink').textContent;
    navigator.clipboard.writeText(link).then(() => {
        alert('Link copied to clipboard!');
    });
}