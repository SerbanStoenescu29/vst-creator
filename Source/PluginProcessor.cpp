#include "PluginProcessor.h"
#include "PluginEditor.h"

juce::AudioProcessorValueTreeState::ParameterLayout VstAiDemoAudioProcessor::createParameterLayout()
{
    juce::AudioProcessorValueTreeState::ParameterLayout layout;

    layout.add(std::make_unique<juce::AudioParameterFloat>(
        "roomSize", "Room Size",
        juce::NormalisableRange<float>(0.0f, 100.0f, 0.1f),
        50.0f));

    layout.add(std::make_unique<juce::AudioParameterFloat>(
        "decay", "Decay",
        juce::NormalisableRange<float>(0.1f, 10.0f, 0.01f),
        2.0f));

    layout.add(std::make_unique<juce::AudioParameterFloat>(
        "preDelay", "Pre-Delay",
        juce::NormalisableRange<float>(0.0f, 200.0f, 0.1f),
        20.0f));

    layout.add(std::make_unique<juce::AudioParameterFloat>(
        "damping", "Damping",
        juce::NormalisableRange<float>(0.0f, 100.0f, 0.1f),
        50.0f));

    layout.add(std::make_unique<juce::AudioParameterFloat>(
        "mix", "Mix",
        juce::NormalisableRange<float>(0.0f, 100.0f, 0.1f),
        50.0f));

    return layout;
}

VstAiDemoAudioProcessor::VstAiDemoAudioProcessor()
    : AudioProcessor(BusesProperties()
          .withInput("Input",  juce::AudioChannelSet::stereo(), true)
          .withOutput("Output", juce::AudioChannelSet::stereo(), true)),
      apvts(*this, nullptr, "PARAMETERS", createParameterLayout())
{
}

void VstAiDemoAudioProcessor::prepareToPlay(double sampleRate, int /*samplesPerBlock*/)
{
    currentSampleRate = sampleRate;
    reverb.setSampleRate(sampleRate);
    reverb.reset();

    // Allocate pre-delay buffer: max 200 ms + a little extra
    preDelayBufferSize = static_cast<int>(sampleRate * (kMaxPreDelayMs / 1000.0)) + 2;
    preDelayBufferL.assign(preDelayBufferSize, 0.0f);
    preDelayBufferR.assign(preDelayBufferSize, 0.0f);
    preDelayWritePos = 0;
}

void VstAiDemoAudioProcessor::releaseResources()
{
    preDelayBufferL.clear();
    preDelayBufferR.clear();
}

bool VstAiDemoAudioProcessor::isBusesLayoutSupported(const BusesLayout& layouts) const
{
    const auto input  = layouts.getMainInputChannelSet();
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

    const int numSamples  = buffer.getNumSamples();
    const int numChannels = buffer.getNumChannels();

    // Read parameters
    const float roomSize   = *apvts.getRawParameterValue("roomSize")  / 100.0f;  // 0..1
    const float decay      = *apvts.getRawParameterValue("decay");                // 0.1..10 s
    const float preDelayMs = *apvts.getRawParameterValue("preDelay");             // 0..200 ms
    const float damping    = *apvts.getRawParameterValue("damping")   / 100.0f;  // 0..1
    const float mix        = *apvts.getRawParameterValue("mix")       / 100.0f;  // 0..1

    // Map decay (0.1..10 s) to Freeverb roomSize-style parameter.
    // Freeverb roomSize: 0..1, values close to 1 give longer decay.
    // We map decay seconds to roomSize: decay range 0.1..10 -> 0.1..0.98 linearly,
    // then multiply by the room size knob so both parameters contribute.
    const float decayNorm = juce::jmap(decay, 0.1f, 10.0f, 0.1f, 0.98f);

    // Update reverb parameters
    juce::Reverb::Parameters params;
    params.roomSize   = roomSize * decayNorm;
    params.damping    = damping;
    params.wetLevel   = mix;
    params.dryLevel   = 1.0f - mix;
    params.freezeMode = 0.0f;
    reverb.setParameters(params);

    // --- Pre-delay ---
    // Temporary buffer holds the pre-delayed signal fed into the reverb.
    juce::AudioBuffer<float> wetBuffer(numChannels, numSamples);

    const int preDelaySamples = juce::jlimit(0,
                                              preDelayBufferSize - 1,
                                              static_cast<int>(preDelayMs * 0.001f * static_cast<float>(currentSampleRate)));

    if (numChannels >= 2)
    {
        const float* inL = buffer.getReadPointer(0);
        const float* inR = buffer.getReadPointer(1);
        float* outL = wetBuffer.getWritePointer(0);
        float* outR = wetBuffer.getWritePointer(1);

        for (int i = 0; i < numSamples; ++i)
        {
            // Write dry input into circular pre-delay buffer
            preDelayBufferL[preDelayWritePos] = inL[i];
            preDelayBufferR[preDelayWritePos] = inR[i];

            // Read from pre-delay buffer
            int readPos = (preDelayWritePos - preDelaySamples + preDelayBufferSize) % preDelayBufferSize;
            outL[i] = preDelayBufferL[readPos];
            outR[i] = preDelayBufferR[readPos];

            preDelayWritePos = (preDelayWritePos + 1) % preDelayBufferSize;
        }

        // Apply reverb (wet+dry mix handled internally by reverb params)
        reverb.processStereo(outL, outR, numSamples);

        // Copy result back to output buffer
        buffer.copyFrom(0, 0, wetBuffer, 0, 0, numSamples);
        buffer.copyFrom(1, 0, wetBuffer, 1, 0, numSamples);
    }
    else if (numChannels == 1)
    {
        const float* inL = buffer.getReadPointer(0);
        float* outL = wetBuffer.getWritePointer(0);

        for (int i = 0; i < numSamples; ++i)
        {
            preDelayBufferL[preDelayWritePos] = inL[i];
            int readPos = (preDelayWritePos - preDelaySamples + preDelayBufferSize) % preDelayBufferSize;
            outL[i] = preDelayBufferL[readPos];
            preDelayWritePos = (preDelayWritePos + 1) % preDelayBufferSize;
        }

        reverb.processMono(outL, numSamples);

        buffer.copyFrom(0, 0, wetBuffer, 0, 0, numSamples);
    }
}

juce::AudioProcessorEditor* VstAiDemoAudioProcessor::createEditor()
{
    return new VstAiDemoAudioProcessorEditor(*this);
}

void VstAiDemoAudioProcessor::getStateInformation(juce::MemoryBlock& destData)
{
    auto state = apvts.copyState();
    std::unique_ptr<juce::XmlElement> xml(state.createXml());
    if (xml != nullptr)
        copyXmlToBinary(*xml, destData);
}

void VstAiDemoAudioProcessor::setStateInformation(const void* data, int sizeInBytes)
{
    std::unique_ptr<juce::XmlElement> xml(getXmlFromBinary(data, sizeInBytes));
    if (xml != nullptr && xml->hasTagName(apvts.state.getType()))
        apvts.replaceState(juce::ValueTree::fromXml(*xml));
}

juce::AudioProcessor* JUCE_CALLTYPE createPluginFilter()
{
    return new VstAiDemoAudioProcessor();
}
