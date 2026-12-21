#include "PluginProcessor.h"
#include "PluginEditor.h"

juce::AudioProcessorValueTreeState::ParameterLayout VstAiDemoAudioProcessor::createParameterLayout()
{
    juce::AudioProcessorValueTreeState::ParameterLayout layout;

    // Delay parameters
    layout.add(std::make_unique<juce::AudioParameterFloat>(
        "delayTime", "Delay Time",
        juce::NormalisableRange<float>(0.0f, 2000.0f, 1.0f),
        350.0f,
        juce::String(),
        juce::AudioProcessorParameter::inputGain,
        [](float value, int) { return juce::String(value, 1) + " ms"; },
        [](const juce::String& text) { return text.dropLastCharacters(3).getFloatValue(); }
    ));

    layout.add(std::make_unique<juce::AudioParameterFloat>(
        "delayFeedback", "Delay Feedback",
        juce::NormalisableRange<float>(0.0f, 95.0f, 1.0f),
        35.0f,
        juce::String(),
        juce::AudioProcessorParameter::genericParameter,
        [](float value, int) { return juce::String(value, 1) + "%"; },
        [](const juce::String& text) { return text.dropLastCharacters(1).getFloatValue(); }
    ));

    layout.add(std::make_unique<juce::AudioParameterFloat>(
        "delayMix", "Delay Mix",
        juce::NormalisableRange<float>(0.0f, 100.0f, 1.0f),
        25.0f,
        juce::String(),
        juce::AudioProcessorParameter::genericParameter,
        [](float value, int) { return juce::String(value, 1) + "%"; },
        [](const juce::String& text) { return text.dropLastCharacters(1).getFloatValue(); }
    ));

    // Reverb parameters
    layout.add(std::make_unique<juce::AudioParameterFloat>(
        "reverbRoomSize", "Reverb Room Size",
        juce::NormalisableRange<float>(0.0f, 100.0f, 1.0f),
        60.0f,
        juce::String(),
        juce::AudioProcessorParameter::genericParameter,
        [](float value, int) { return juce::String(value, 1) + "%"; },
        [](const juce::String& text) { return text.dropLastCharacters(1).getFloatValue(); }
    ));

    layout.add(std::make_unique<juce::AudioParameterFloat>(
        "reverbDamping", "Reverb Damping",
        juce::NormalisableRange<float>(0.0f, 100.0f, 1.0f),
        40.0f,
        juce::String(),
        juce::AudioProcessorParameter::genericParameter,
        [](float value, int) { return juce::String(value, 1) + "%"; },
        [](const juce::String& text) { return text.dropLastCharacters(1).getFloatValue(); }
    ));

    layout.add(std::make_unique<juce::AudioParameterFloat>(
        "reverbMix", "Reverb Mix",
        juce::NormalisableRange<float>(0.0f, 100.0f, 1.0f),
        25.0f,
        juce::String(),
        juce::AudioProcessorParameter::genericParameter,
        [](float value, int) { return juce::String(value, 1) + "%"; },
        [](const juce::String& text) { return text.dropLastCharacters(1).getFloatValue(); }
    ));

    return layout;
}

VstAiDemoAudioProcessor::VstAiDemoAudioProcessor()
    : AudioProcessor(BusesProperties()
          .withInput("Input", juce::AudioChannelSet::stereo(), true)
          .withOutput("Output", juce::AudioChannelSet::stereo(), true)),
      apvts(*this, nullptr, "PARAMETERS", createParameterLayout())
{
}

void VstAiDemoAudioProcessor::prepareToPlay(double sampleRate, int samplesPerBlock)
{
    currentSampleRate = sampleRate;
    
    // Prepare delay lines (max 2000ms)
    int maxDelaySamples = static_cast<int>(2.0 * sampleRate);
    delayLineL.setMaximumDelayInSamples(maxDelaySamples);
    delayLineR.setMaximumDelayInSamples(maxDelaySamples);
    
    // Prepare reverb
    reverbL.setSampleRate(sampleRate);
    reverbR.setSampleRate(sampleRate);
}

void VstAiDemoAudioProcessor::releaseResources()
{
}

bool VstAiDemoAudioProcessor::isBusesLayoutSupported(const BusesLayout& layouts) const
{
    const auto input = layouts.getMainInputChannelSet();
    const auto output = layouts.getMainOutputChannelSet();
    return input == output &&
           (output == juce::AudioChannelSet::mono() ||
            output == juce::AudioChannelSet::stereo());
}

void VstAiDemoAudioProcessor::processBlock(juce::AudioBuffer<float>& buffer,
                                            juce::MidiBuffer& midiMessages)
{
    juce::ScopedNoDenormals noDenormals;
    juce::ignoreUnused(midiMessages);
    
    auto numSamples = buffer.getNumSamples();
    auto numChannels = buffer.getNumChannels();
    
    if (numChannels < 2)
        return;
    
    // Get parameter values
    float delayTimeMs = apvts.getRawParameterValue("delayTime")->load();
    float delayFeedbackPercent = apvts.getRawParameterValue("delayFeedback")->load();
    float delayMixPercent = apvts.getRawParameterValue("delayMix")->load();
    
    float reverbRoomSizePercent = apvts.getRawParameterValue("reverbRoomSize")->load();
    float reverbDampingPercent = apvts.getRawParameterValue("reverbDamping")->load();
    float reverbMixPercent = apvts.getRawParameterValue("reverbMix")->load();
    
    // Convert to normalized values
    float delayFeedback = delayFeedbackPercent / 100.0f;
    float delayMixWet = delayMixPercent / 100.0f;
    float delayMixDry = 1.0f - delayMixWet;
    
    float reverbRoomSize = juce::jlimit(0.0f, 1.0f, reverbRoomSizePercent / 100.0f);
    float reverbDamping = juce::jlimit(0.0f, 1.0f, reverbDampingPercent / 100.0f);
    float reverbMixWet = reverbMixPercent / 100.0f;
    float reverbMixDry = 1.0f - reverbMixWet;
    
    // Calculate delay time in samples
    float delaySamples = (delayTimeMs / 1000.0f) * static_cast<float>(currentSampleRate);
    delaySamples = juce::jlimit(0.0f, static_cast<float>(delayLineL.getMaximumDelayInSamples()), delaySamples);
    
    // Set delay
    delayLineL.setDelay(delaySamples);
    delayLineR.setDelay(delaySamples);
    
    // Set reverb parameters
    juce::Reverb::Parameters reverbParams;
    reverbParams.roomSize = reverbRoomSize;
    reverbParams.damping = reverbDamping;
    reverbParams.wetLevel = 1.0f;
    reverbParams.dryLevel = 1.0f;
    reverbParams.width = 1.0f;
    reverbParams.freezeMode = 0.0f;
    
    reverbL.setParameters(reverbParams);
    reverbR.setParameters(reverbParams);
    
    // Get pointers to left and right channels
    auto* leftChannel = buffer.getWritePointer(0);
    auto* rightChannel = buffer.getWritePointer(1);
    
    // Process each sample
    for (int i = 0; i < numSamples; ++i)
    {
        // Apply delay with feedback
        float delayedL = delayLineL.getSample(0);
        float delayedR = delayLineR.getSample(0);
        
        float inputL = leftChannel[i];
        float inputR = rightChannel[i];
        
        // Mix delay
        float delayOutL = inputL * delayMixDry + delayedL * delayMixWet;
        float delayOutR = inputR * delayMixDry + delayedR * delayMixWet;
        
        // Push to delay with feedback
        delayLineL.pushSample(inputL + delayedL * delayFeedback);
        delayLineR.pushSample(inputR + delayedR * delayFeedback);
        
        // Apply reverb to delayed signal
        float reverbOutL = delayOutL;
        float reverbOutR = delayOutR;
        reverbL.processStereo(&reverbOutL, &reverbOutR, 1);
        
        // Mix reverb
        float finalL = delayOutL * reverbMixDry + reverbOutL * reverbMixWet;
        float finalR = delayOutR * reverbMixDry + reverbOutR * reverbMixWet;
        
        leftChannel[i] = finalL;
        rightChannel[i] = finalR;
    }
}

juce::AudioProcessorEditor* VstAiDemoAudioProcessor::createEditor()
{
    return new VstAiDemoAudioProcessorEditor(*this);
}

void VstAiDemoAudioProcessor::getStateInformation(juce::MemoryBlock& destData)
{
    auto state = apvts.copyStateToXml();
    copyXmlToBinary(*state, destData);
}

void VstAiDemoAudioProcessor::setStateInformation(const void* data, int sizeInBytes)
{
    auto xmlState = getXmlFromBinary(data, sizeInBytes);
    if (xmlState != nullptr)
        apvts.replaceState(juce::ValueTree::fromXml(*xmlState));
}

juce::AudioProcessor* JUCE_CALLTYPE createPluginFilter()
{
    return new VstAiDemoAudioProcessor();
}